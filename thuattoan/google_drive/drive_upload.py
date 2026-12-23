"""Đọc video từ Google Drive và đẩy video tai nạn lên thư mục "accident".

    pip install google-api-python-client google-auth-oauthlib
    python -m thuattoan.google_drive.drive_upload video_inputt/v1.mp4 video_inputt/v2.mp4

Đặt file client_secret_*.json (OAuth Desktop) ở thư mục gốc dự án.
Lần đầu chạy sẽ mở trình duyệt để đăng nhập, sau đó dùng lại token_upload.json.
"""
import mimetypes
import re
from pathlib import Path

from google.auth.exceptions import RefreshError
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload, MediaIoBaseDownload

from thuattoan.config import apply

ROOT = Path(__file__).resolve().parents[2]
# token riêng: token.json của script phân tích chỉ có quyền đọc, không upload được
TOKEN_FILE = ROOT / "token_upload.json"
SCOPES = ["https://www.googleapis.com/auth/drive"]

SOURCE_FOLDER_ID = "1b_-BsRsl6OQS1t9r2VlO1i71jzK3f4rQ"   # thư mục chứa video cần xử lý
FOLDER_NAME = "accident"
PARENT_ID = None        # None = My Drive; hoặc dán ID thư mục cha muốn chứa "accident"
FOLDER_MIME = "application/vnd.google-apps.folder"
apply("drive", globals())


def get_drive_service():
    creds = None
    if TOKEN_FILE.exists():
        creds = Credentials.from_authorized_user_file(str(TOKEN_FILE), SCOPES)
    if creds and not creds.valid and creds.refresh_token:
        try:
            creds.refresh(Request())
        except RefreshError:             # token hết hạn hẳn / bị thu hồi -> đăng nhập lại
            creds = None
    if not creds or not creds.valid:
        secrets = sorted(ROOT.glob("client_secret*.json"))
        if not secrets:
            raise FileNotFoundError(f"Không tìm thấy client_secret*.json trong {ROOT}")
        flow = InstalledAppFlow.from_client_secrets_file(str(secrets[0]), SCOPES)
        creds = flow.run_local_server(port=0)
    TOKEN_FILE.write_text(creds.to_json(), encoding="utf-8")
    return build("drive", "v3", credentials=creds)


def _find(service, name, parent, mime=None):
    """ID của file/thư mục trùng tên trong parent, hoặc None."""
    safe = name.replace("\\", "\\\\").replace("'", "\\'")
    query = f"name = '{safe}' and '{parent}' in parents and trashed = false"
    if mime:
        query += f" and mimeType = '{mime}'"
    files = service.files().list(q=query, fields="files(id)", pageSize=1).execute().get("files", [])
    return files[0]["id"] if files else None


def get_or_create_folder(service, name=FOLDER_NAME, parent=PARENT_ID):
    parent = parent or "root"
    folder_id = _find(service, name, parent, FOLDER_MIME)
    if folder_id:
        return folder_id
    body = {"name": name, "mimeType": FOLDER_MIME, "parents": [parent]}
    return service.files().create(body=body, fields="id").execute()["id"]


def upload_video(service, path, folder_id):
    """Upload 1 video; nếu đã có file trùng tên thì bỏ qua. Trả về ID trên Drive."""
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(f"Không tìm thấy video: {path}")
    existing = _find(service, path.name, folder_id)
    if existing:
        print(f"  đã có trên Drive, bỏ qua: {path.name}")
        return existing
    mime = mimetypes.guess_type(path.name)[0] or "video/mp4"
    media = MediaFileUpload(str(path), mimetype=mime, chunksize=8 * 1024 * 1024, resumable=True)
    request = service.files().create(
        body={"name": path.name, "parents": [folder_id]}, media_body=media, fields="id")
    response = None
    while response is None:
        status, response = request.next_chunk(num_retries=3)
        if status:
            print(f"  {path.name}: {status.progress():.0%}")
    print(f"  đã upload: {path.name}")
    return response["id"]


def list_videos(service, folder_id):
    """[{"id", "name"}] mọi video trong thư mục, sắp theo tên."""
    query = f"'{folder_id}' in parents and mimeType contains 'video/' and trashed = false"
    files, token = [], None
    while True:
        res = service.files().list(q=query, fields="nextPageToken, files(id, name)",
                                   pageSize=1000, pageToken=token).execute()
        files += res.get("files", [])
        token = res.get("nextPageToken")
        if not token:
            return sorted(files, key=lambda f: f["name"])


def safe_name(name):
    """Bỏ ký tự không dùng được trong tên file Windows."""
    return re.sub(r'[<>:"/\\|?*]+', "_", name).strip(" .") or "video.mp4"


def download_video(service, file_id, dest):
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    request = service.files().get_media(fileId=file_id)
    with open(dest, "wb") as f:
        downloader = MediaIoBaseDownload(f, request, chunksize=8 * 1024 * 1024)
        done = False
        while not done:
            _, done = downloader.next_chunk(num_retries=3)
    return dest


def upload_accidents(video_paths, service=None):
    """Upload danh sách video vào thư mục accident. Trả về {tên: ID | None nếu lỗi}."""
    if not video_paths:
        print("Không có video tai nạn nào để upload.")
        return {}
    service = service or get_drive_service()
    folder_id = get_or_create_folder(service)
    results = {}
    for p in map(Path, video_paths):
        try:
            results[p.name] = upload_video(service, p, folder_id)
        except Exception as e:           # một file lỗi không làm dừng các file khác
            print(f"  LỖI {p.name}: {e}")
            results[p.name] = None
    return results


if __name__ == "__main__":
    import sys

    if len(sys.argv) < 2:
        raise SystemExit("Cách dùng: python -m thuattoan.google_drive.drive_upload video1.mp4 [...]")
    upload_accidents(sys.argv[1:])
