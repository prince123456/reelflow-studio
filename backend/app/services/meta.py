"""Instagram Reels and Facebook Page publishing through the Graph API.

Tokens go in the Authorization header so they never appear in URLs or logs.
Publishing calls are deliberately not retried: a blind retry can double-post.
"""
import time

import httpx

from ..config import GRAPH_VERSION
from . import net

GRAPH = f"https://graph.facebook.com/{GRAPH_VERSION}"
POLL_SECONDS = 5


def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def instagram_reel(cfg: dict, video_url: str, caption: str) -> str:
    ig, headers = cfg["ig_user_id"], _auth(cfg["ig_access_token"])
    data = {"media_type": "REELS", "video_url": video_url, "caption": caption[:2200], "share_to_feed": "true"}
    if cfg.get("ai_disclosure") == "true":
        data["is_ai_generated"] = "true"
    with net.client(120) as c:
        container = net.check(c.post(f"{GRAPH}/{ig}/media", headers=headers, data=data), "Instagram container")["id"]
        for _ in range(120):
            status = net.check(c.get(f"{GRAPH}/{container}", headers=headers,
                                     params={"fields": "status_code,status"}), "Instagram status")
            if status.get("status_code") == "FINISHED":
                break
            if status.get("status_code") in ("ERROR", "EXPIRED"):
                raise RuntimeError(f"Instagram rejected the video: {status.get('status', status['status_code'])}")
            time.sleep(POLL_SECONDS)
        else:
            raise RuntimeError("Instagram was still processing after 10 minutes.")
        media = net.check(c.post(f"{GRAPH}/{ig}/media_publish", headers=headers,
                                 data={"creation_id": container}), "Instagram publish")["id"]
        try:
            info = net.check(c.get(f"{GRAPH}/{media}", headers=headers, params={"fields": "permalink"}), "permalink")
            return info.get("permalink", "")
        except (RuntimeError, httpx.HTTPError):
            return ""  # published; only the link lookup failed


def _facebook_wait(c: httpx.Client, video_id: str, headers: dict) -> tuple[str, bool]:
    """Return (permalink, finished). Raises only if Facebook reports a processing error."""
    link = f"https://www.facebook.com/watch/?v={video_id}"
    for _ in range(60):
        try:
            info = net.check(c.get(f"{GRAPH}/{video_id}", headers=headers,
                                   params={"fields": "status,permalink_url"}), "Facebook status")
        except (RuntimeError, httpx.HTTPError):
            return link, False
        url = info.get("permalink_url")
        if url:
            link = url if url.startswith("http") else f"https://www.facebook.com{url}"
        state = info.get("status", {}).get("video_status")
        if state == "ready":
            return link, True
        if state == "error":
            raise RuntimeError("Facebook could not process the video.")
        time.sleep(POLL_SECONDS)
    return link, False


def facebook_video(cfg: dict, video_url: str, title: str, description: str, as_reel: bool) -> tuple[str, bool]:
    page, token = cfg["fb_page_id"], cfg["fb_access_token"]
    headers = _auth(token)
    with net.client(300) as c:
        if not as_reel:
            vid = net.check(c.post(f"{GRAPH}/{page}/videos", headers=headers,
                                   data={"file_url": video_url, "title": title[:250], "description": description}),
                            "Facebook video publish")["id"]
            return _facebook_wait(c, vid, headers)
        start = net.check(c.post(f"{GRAPH}/{page}/video_reels", headers=headers,
                                 data={"upload_phase": "start"}), "Facebook Reel start")
        vid, upload_url = start["video_id"], start["upload_url"]
        if not upload_url.startswith("https://rupload.facebook.com/"):
            raise RuntimeError("Unexpected Facebook upload host; refusing to send the token there.")
        net.check(c.post(upload_url, headers={"Authorization": f"OAuth {token}", "file_url": video_url}),
                  "Facebook Reel upload")
        net.check(c.post(f"{GRAPH}/{page}/video_reels", headers=headers,
                         data={"upload_phase": "finish", "video_id": vid, "video_state": "PUBLISHED",
                               "description": description}), "Facebook Reel publish")
        return _facebook_wait(c, vid, headers)
