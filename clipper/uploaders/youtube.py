"""YouTube Shorts upload through the official YouTube Data API."""
from pathlib import Path

from ..config import DATA

SCOPES = ["https://www.googleapis.com/auth/youtube.upload"]
SECRET = DATA / "youtube_client_secret.json"
TOKEN = DATA / "youtube_token.json"


def _creds(interactive=False):
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    creds = Credentials.from_authorized_user_file(str(TOKEN), SCOPES) if TOKEN.exists() else None
    if creds and creds.expired and creds.refresh_token:
        creds.refresh(Request())
        TOKEN.write_text(creds.to_json())
    if not (creds and creds.valid):
        if not interactive:
            raise RuntimeError("YouTube isn't signed in. Run: python -m clipper auth youtube")
        if not SECRET.exists():
            raise RuntimeError(f"Put your Google OAuth client file at {SECRET} (see CLIPPER.md)")
        from google_auth_oauthlib.flow import InstalledAppFlow
        creds = InstalledAppFlow.from_client_secrets_file(str(SECRET), SCOPES).run_local_server(port=0)
        TOKEN.write_text(creds.to_json())
    return creds


def auth():
    _creds(interactive=True)
    print("YouTube signed in.")


def upload(video: Path, title, description, tags, privacy="public"):
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaFileUpload
    yt = build("youtube", "v3", credentials=_creds(), cache_discovery=False)
    body = {"snippet": {"title": title[:100], "description": description[:4900],
                        "tags": [t.lstrip("#") for t in tags][:15], "categoryId": "24"},
            "status": {"privacyStatus": privacy, "selfDeclaredMadeForKids": False}}
    req = yt.videos().insert(part="snippet,status", body=body,
                             media_body=MediaFileUpload(str(video), chunksize=8 * 2**20, resumable=True))
    resp = None
    while resp is None:
        _, resp = req.next_chunk()
    return f"https://youtube.com/shorts/{resp['id']}"
