from pathlib import Path

from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

from ..schemas import Script


def build_body(script: Script, vertical: bool, privacy: str, ai_disclosure: bool) -> dict:
    title = script.title.replace("<", "").replace(">", "").strip()
    description = script.description.replace("<", "").replace(">", "")
    tags = list(script.hashtags)
    if vertical:
        tags = ["#Shorts"] + [t for t in tags if t.lower() != "#shorts"]
        title = f"{title[:92].rstrip()} #Shorts"
    else:
        tags = [t for t in tags if t.lower() != "#shorts"]
    description = f"{description}\n\n{' '.join(tags)}".strip()
    status = {"privacyStatus": privacy, "selfDeclaredMadeForKids": False}
    if ai_disclosure:
        status["containsSyntheticMedia"] = True
    return {
        "snippet": {"title": title[:100], "description": description.encode()[:5000].decode(errors="ignore"),
                    "categoryId": "22", "tags": [t.lstrip("#") for t in tags]},
        "status": status,
    }


def upload(cfg: dict, path: Path, script: Script, vertical: bool) -> tuple[str, str]:
    creds = Credentials(
        token=None, refresh_token=cfg["yt_refresh_token"], client_id=cfg["yt_client_id"],
        client_secret=cfg["yt_client_secret"], token_uri="https://oauth2.googleapis.com/token")
    service = build("youtube", "v3", credentials=creds, cache_discovery=False)
    request = service.videos().insert(
        part="snippet,status",
        body=build_body(script, vertical, cfg["yt_privacy"], cfg["ai_disclosure"] == "true"),
        media_body=MediaFileUpload(str(path), mimetype="video/mp4", chunksize=8 * 1024 * 1024, resumable=True))
    response = None
    while response is None:
        _, response = request.next_chunk(num_retries=3)  # resumable: retries cannot duplicate
    video_id = response["id"]
    url = f"https://www.youtube.com/{'shorts/' if vertical else 'watch?v='}{video_id}"
    note = ""
    actual = response.get("status", {}).get("privacyStatus")
    if actual and actual != cfg["yt_privacy"]:
        note = f"YouTube set the video to {actual}. Unaudited API projects are locked to private."
    return url, note
