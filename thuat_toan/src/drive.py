import csv
import hashlib
import json
from datetime import datetime
from pathlib import Path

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

    token = Path(c["token"])
    scopes = [c["scope"]]
    if login:
        clients = list(Path().glob(c["client_secret"]))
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


def artifacts(folder, files):
    if folder.is_symlink() or folder.resolve() != folder.parent.resolve() / folder.name:
        raise DriveError("Thư mục kết quả không hợp lệ.")
    clip = folder / files["clip"]
    if not clip.exists():
        return []
    table = folder / files["csv"]
    if not table.is_file() or table.is_symlink():
        raise DriveError(f"Thiếu CSV hợp lệ. {table.name}")
    with table.open(encoding="utf-8-sig", newline="") as stream:
        row = next(csv.DictReader(stream), {})
    camera = row.get("camera_type")
    if camera not in ("dash_cam", "cctv", "unknown"):
        raise DriveError("CSV chưa đủ thông tin camera.")
    graph = {"dash_cam": "flow", "cctv": "tracks"}.get(camera)
    paths = [table, folder / files["scores"]]
    if graph:
        paths.append(folder / files[graph])
    paths.append(clip)
    for path in paths:
        if not path.is_file() or path.is_symlink() or not path.stat().st_size:
            raise DriveError(f"Tệp thiếu, trống hoặc không hợp lệ. {path.name}")
    return paths


def checksum(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "md5").hexdigest()


class Uploader:
    def __init__(self, cfg):
        self.c = cfg["drive"]
        self.files = cfg["files"]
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
            mime = "text/csv" if path.name == self.files["csv"] else None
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
        entry = dict(time=datetime.now().astimezone().isoformat(timespec="seconds"),
                     folder=folder.name, destination=self.c["folder_id"])
        try:
            paths = artifacts(folder, self.files)
            if not paths:
                entry["status"] = "SKIP"
                print(folder.name, "Bỏ qua vì không có clip tổng hợp.")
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
            entry.update(url=dest.get("webViewLink"), files=[p.name for p in paths])
            changed = self.sync(dest, paths)
            entry.update(status="OK", changed=changed)
            self.done += 1
            print(folder.name, f"Drive đã xác minh {len(paths)} tệp, tải mới hoặc cập nhật {len(changed)}.", flush=True)
        except Exception as exc:
            entry.update(status="ERROR", error=describe(exc))
            self.failed += 1
            print(folder.name, "Lỗi Drive", entry["error"], flush=True)
        finally:
            try:
                log = Path(self.c["log"])
                log.parent.mkdir(parents=True, exist_ok=True)
                with log.open("a", encoding="utf-8") as stream:
                    stream.write(json.dumps(entry, ensure_ascii=False) + "\n")
            except OSError as exc:
                print("Không ghi được log Drive", exc)

    def finish(self):
        print(f"Drive đã xác minh {self.done} thư mục, lỗi {self.failed}.")
        return int(bool(self.failed))
