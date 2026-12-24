"""One visual asset per scene: a ComfyUI image, or a Pexels stock video."""
import json
import random
import time
import uuid
from pathlib import Path

from ..schemas import Scene
from . import net


# ---------------------------------------------------------------- ComfyUI
def comfy_reachable(url: str) -> bool:
    if not url:
        return False
    try:
        with net.client(5) as c:
            return c.get(f"{url.rstrip('/')}/system_stats").status_code == 200
    except Exception:
        return False


def fill_workflow(template: str, prompt: str, width: int, height: int, seed: int) -> dict:
    """Replace {{prompt}}, {{width}}, {{height}}, {{seed}} inside the parsed JSON (safe for quotes)."""
    values = {"{{prompt}}": prompt, "{{width}}": width, "{{height}}": height, "{{seed}}": seed}

    def walk(node):
        if isinstance(node, dict):
            return {k: walk(v) for k, v in node.items()}
        if isinstance(node, list):
            return [walk(v) for v in node]
        if isinstance(node, str):
            if node in values:
                return values[node]
            for key, value in values.items():
                node = node.replace(key, str(value))
        return node

    for needed in ("{{prompt}}", "{{width}}", "{{height}}"):
        if needed not in template:
            raise RuntimeError(f"The ComfyUI workflow must contain the placeholder {needed}")
    return walk(json.loads(template))


def comfy_image(url: str, template: str, prompt: str, size: tuple[int, int], dest: Path, timeout: float = 600) -> Path:
    url = url.rstrip("/")
    workflow = fill_workflow(template, prompt, *size, random.randint(1, 2**31))
    with net.client(60) as c:
        data = net.check(c.post(f"{url}/prompt", json={"prompt": workflow, "client_id": uuid.uuid4().hex}), "ComfyUI submit")
        prompt_id = data["prompt_id"]
        deadline = time.time() + timeout
        while time.time() < deadline:
            history = net.check(c.get(f"{url}/history/{prompt_id}"), "ComfyUI history")
            entry = history.get(prompt_id)
            if entry:
                if entry.get("status", {}).get("status_str") == "error":
                    raise RuntimeError("ComfyUI reported an execution error; check its console.")
                for output in entry.get("outputs", {}).values():
                    for image in output.get("images", []):
                        params = {k: image.get(k, "") for k in ("filename", "subfolder", "type")}
                        return net.download(f"{url}/view", dest, params)
                raise RuntimeError("ComfyUI finished without producing an image.")
            time.sleep(2)
    raise RuntimeError("Timed out waiting for ComfyUI.")


# ---------------------------------------------------------------- Pexels
def pick_file(files: list[dict], size: tuple[int, int]) -> dict | None:
    """Smallest MP4 that still covers the target; otherwise the largest available."""
    mp4 = [f for f in files if f.get("file_type") == "video/mp4" and f.get("width") and f.get("height")]
    if not mp4:
        return None
    area = lambda f: f["width"] * f["height"]
    covering = [f for f in mp4 if f["width"] >= size[0] and f["height"] >= size[1]]
    return min(covering, key=area) if covering else max(mp4, key=area)


def pexels_video(api_key: str, scene: Scene, size: tuple[int, int], dest: Path, used: set[int]) -> Path:
    orientation = "portrait" if size[1] > size[0] else "landscape"
    queries = [scene.pexels_query, " ".join(scene.pexels_query.split()[:2]), "abstract background"]
    with net.client(60) as c:
        for query in queries:
            data = net.check(
                c.get("https://api.pexels.com/videos/search", headers={"Authorization": api_key},
                      params={"query": query, "orientation": orientation, "per_page": 15}),
                "Pexels search",
            )
            videos = data.get("videos", [])
            for video in [v for v in videos if v["id"] not in used] or videos:
                chosen = pick_file(video.get("video_files", []), size)
                if chosen:
                    used.add(video["id"])
                    return net.download(chosen["link"], dest)
    raise RuntimeError(f"Pexels found no video for '{scene.pexels_query}'.")


# ---------------------------------------------------------------- choose source
def choose_source(requested: str, cfg: dict) -> str:
    if requested in ("auto", "comfyui") and comfy_reachable(cfg["comfyui_url"]):
        return "comfyui"
    if requested == "comfyui":
        raise RuntimeError("ComfyUI is not reachable. Check the URL in Settings.")
    if not cfg["pexels_api_key"]:
        raise RuntimeError("No visual source: ComfyUI is unreachable and no Pexels API key is set.")
    return "pexels"


def fetch(source: str, cfg: dict, scene: Scene, size: tuple[int, int], workdir: Path, index: int, used: set[int]) -> Path:
    if source == "comfyui":
        return comfy_image(cfg["comfyui_url"], cfg["comfyui_workflow"], scene.visual_prompt, size,
                           workdir / f"visual_{index:03}.png")
    return pexels_video(cfg["pexels_api_key"], scene, size, workdir / f"visual_{index:03}.mp4", used)
