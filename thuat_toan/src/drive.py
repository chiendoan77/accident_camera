import hashlib
from pathlib import Path

from .bao_cao import read_csv, read_reviews, review_name, video_folder

ROOT = Path(__file__).resolve().parents[2]
FOLDER = "application/vnd.google-apps.folder"
MARKER = {"source": "thuat_toan"}


class DriveError(Exception):
    pass


def connect(c, login=False):
    import httplib2
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from google_auth_httplib2 import AuthorizedHttp
    from google_auth_oauthlib.flow import InstalledAppFlow
    from googleapiclient.discovery import build

    token = ROOT / c["token"]
    scopes = [c["scope"]]
    if login:
        clients = list(ROOT.glob(c["client_secret"]))
        if len(clients) != 1:
            raise DriveError("Cần đúng một tệp OAuth Desktop theo drive.client_secret.")
        flow = InstalledAppFlow.from_client_secrets_file(str(clients[0]), scopes)
        creds = flow.run_local_server(
            host="127.0.0.1", port=0, timeout_seconds=c["login_timeout_s"], prompt="consent",
            authorization_prompt_message="Hãy cấp quyền Google Drive trong trình duyệt vừa mở.",
            success_message="Google Drive connected. You can close this tab.")
        if not creds.refresh_token:
            raise DriveError("Chưa nhận được quyền truy cập ngoại tuyến.")
    elif token.is_file():
        creds = Credentials.from_authorized_user_file(str(token))
        if not creds.has_scopes(scopes):
            raise DriveError("Thiếu quyền ghi. Chạy py main.py --drive-login.")
        if not creds.valid:
            creds.refresh(Request())
    else:
        raise DriveError("Chưa đăng nhập. Chạy py main.py --drive-login.")
    http = AuthorizedHttp(creds, http=httplib2.Http(timeout=c["request_timeout_s"]))
    api = build("drive", "v3", http=http, cache_discovery=False).files()

    def metadata(ident):
        return api.get(fileId=ident, supportsAllDrives=True,
                       fields="name,mimeType,parents,trashed,capabilities(canAddChildren)").execute(
                           num_retries=c["retries"])

    dest = metadata(c["folder_id"])
    if dest["mimeType"] != FOLDER or dest.get("trashed") or dest["name"] != c["folder_name"]:
        raise DriveError("Thư mục đích không khớp cấu hình.")
    if c.get("parent_name") and not any(metadata(p)["name"] == c["parent_name"] for p in dest.get("parents", [])):
        raise DriveError("Tên thư mục cha không khớp cấu hình.")
    if not dest["capabilities"]["canAddChildren"]:
        raise DriveError("Tài khoản không có quyền tải vào thư mục này.")
    if login:
        token.parent.mkdir(parents=True, exist_ok=True)
        token.write_text(creds.to_json(), encoding="utf-8")
    return api


def describe(exc):
    if isinstance(exc, DriveError):
        return str(exc)
    if hasattr(exc, "resp"):
        return f"Google Drive HTTP {exc.resp.status}. Kiểm tra quyền và dung lượng."
    if type(exc).__name__ in ("RefreshError", "AccessDeniedError", "InvalidGrantError"):
        return "Quyền Google đã hết hạn hoặc bị từ chối. Chạy py main.py --drive-login."
    return f"{type(exc).__name__}. Kiểm tra kết nối và cấu hình Drive."


def login(cfg):
    try:
        connect(cfg, login=True)
    except Exception as exc:
        print("Đăng nhập Drive thất bại.", describe(exc))
        return 1
    print("Đã xác nhận quyền ghi vào", cfg["folder_name"])
    return 0


def artifacts(folder, cfg):
    if folder.is_symlink() or folder.resolve() != folder.parent.resolve() / folder.name:
        raise DriveError("Thư mục kết quả không hợp lệ.")
    videos = [row["video"] for row in read_csv(folder.parent / cfg["labels"])
              if video_folder(row["video"], cfg).casefold() == folder.name.casefold()]
    if not videos:
        return []
    if len(videos) != 1:
        raise DriveError("Nhiều video trùng thư mục kết quả.")
    video = videos[0]
    table = folder / review_name(video, cfg)
    if not table.is_file() or table.is_symlink():
        raise DriveError(f"Thiếu CSV hợp lệ. {table.name}")
    rows = read_reviews(table)
    template = cfg["clip"] if rows and "clip_cua_so" in rows[0] else cfg["legacy_clip"]
    allowed = {
        (template.format(name=video.replace(".", "_"), index=i, level=level), level)
        for i in range(1, len(rows) + 1) for level in ("xac_nhan", "nghi_ngo")
    }
    clips = []
    for row in rows:
        if row["duyet"].strip().lower() != "dung":
            continue
        name = row["clip"]
        if (name, row["muc"]) not in allowed or Path(name).name != name:
            raise DriveError("Tên clip trong CSV không hợp lệ.")
        allowed.remove((name, row["muc"]))
        path = folder / name
        if not path.is_file() or path.is_symlink() or not path.stat().st_size:
            raise DriveError(f"Tệp thiếu, trống hoặc không hợp lệ. {path.name}")
        clips.append(path)
    return [table, *clips] if clips else []


def checksum(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "md5").hexdigest()


class Uploader:
    def __init__(self, cfg):
        self.c = cfg["drive"]
        self.cfg = cfg["detect"]
        self.api = None
        self.connection_error = None
        self.failed = 0
        self.done = 0

    def children(self, parent, name=None):
        query = f"'{parent}' in parents and trashed = false"
        if name is not None:
            escaped = name.replace("\\", "\\\\").replace("'", "\\'")
            query += f" and name = '{escaped}'"
        page = None
        results = {}
        while True:
            data = self.api.list(q=query, pageToken=page, supportsAllDrives=True,
                                 includeItemsFromAllDrives=True,
                                 fields="nextPageToken,files(id,name,mimeType,md5Checksum,appProperties,webViewLink)"
                                 ).execute(num_retries=self.c["retries"])
            for item in data["files"]:
                if item["name"] in results:
                    raise DriveError(f"Drive có nhiều mục trùng tên {item['name']}.")
                results[item["name"]] = item
            page = data.get("nextPageToken")
            if not page:
                return results

    def destination(self, name):
        parent = self.c["folder_id"]
        existing = self.children(parent, name).get(name)
        if existing:
            if existing["mimeType"] != FOLDER:
                raise DriveError(f"Tên {name} đã được dùng cho tệp trên Drive.")
            return existing
        body = dict(name=name, parents=[parent], mimeType=FOLDER, appProperties=MARKER)
        return self.api.create(body=body, fields="id,webViewLink", supportsAllDrives=True).execute()

    def sync(self, dest, paths):
        from googleapiclient.http import MediaFileUpload

        existing = self.children(dest["id"])
        changed = []
        hashes = {p.name: checksum(p) for p in paths}
        pending = [p for p in paths if existing.get(p.name, {}).get("md5Checksum") != hashes[p.name]]
        for path in pending:
            old = existing.get(path.name)
            if old and old.get("appProperties") != MARKER:
                raise DriveError(f"Giữ nguyên tệp khác đã có trên Drive. {path.name}")
        for path in pending:
            old = existing.get(path.name)
            mime = "text/csv" if path.suffix.lower() == ".csv" else None
            media = MediaFileUpload(str(path), mimetype=mime, resumable=True)
            try:
                args = dict(media_body=media, supportsAllDrives=True, fields="id")
                if old:
                    request = self.api.update(fileId=old["id"], **args)
                else:
                    body = dict(name=path.name, parents=[dest["id"]], appProperties=MARKER)
                    request = self.api.create(body=body, **args)
                request.execute(num_retries=self.c["retries"])
            finally:
                media.stream().close()
            changed.append(path.name)
        remote = self.children(dest["id"]) if changed else existing
        for name, digest in hashes.items():
            if remote.get(name, {}).get("md5Checksum") != digest:
                raise DriveError(f"Chưa xác minh được nội dung {name} trên Drive.")
        return changed

    def upload(self, folder):
        try:
            paths = artifacts(folder, self.cfg)
            if not paths:
                print(folder.name, "Bỏ qua vì chưa có clip được duyệt đúng.")
                return
            if self.connection_error:
                raise DriveError(self.connection_error)
            if self.api is None:
                try:
                    self.api = connect(self.c)
                except Exception as exc:
                    self.connection_error = describe(exc)
                    raise
            dest = self.destination(folder.name)
            changed = self.sync(dest, paths)
            self.done += 1
            print(folder.name, f"Drive đã xác minh {len(paths)} tệp, tải mới hoặc cập nhật {len(changed)}.", flush=True)
        except Exception as exc:
            self.failed += 1
            print(folder.name, "Lỗi Drive", describe(exc), flush=True)

    def finish(self):
        print(f"Drive đã xác minh {self.done} thư mục, lỗi {self.failed}.")
        return int(bool(self.failed))
