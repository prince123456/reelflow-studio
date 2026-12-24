"""Real FFmpeg rendering with the network services (LLM, TTS, stock video, Meta) faked."""
import json
import subprocess

import httpx
import pytest
from fastapi.testclient import TestClient

from app import config, pipeline, publisher, settings_store
from app.db import get_job
from app.main import app
from app.schemas import JobRequest, Script
from app.services import ffmpeg, llm, meta, net, r2, tts, visuals, youtube

SCRIPT = {"title": "Small steps", "description": "Why they work.", "caption": "Start today",
          "hashtags": ["#focus", "habits"],
          "scenes": [{"narration": "Start before you feel ready.", "visual_prompt": "sunrise", "pexels_query": "sunrise"},
                     {"narration": "Then do it again tomorrow.", "visual_prompt": "runner", "pexels_query": "runner"}]}


def media(args, dest):
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *args, str(dest)], check=True)
    return dest


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(pipeline, "start_worker", lambda: None)  # tests run tasks inline
    with TestClient(app) as c:
        yield c


@pytest.fixture
def fakes(monkeypatch):
    def fake_tts(text, voice, dest):
        media(["-f", "lavfi", "-i", "sine=frequency=300:duration=1.6"], dest)
        return []

    def fake_fetch(source, cfg, scene, size, workdir, index, used):
        if index % 2:  # exercise both the image (Ken Burns) and video paths
            return media(["-f", "lavfi", "-i", "testsrc2=size=640x360", "-t", "1"], workdir / f"visual_{index}.mp4")
        return media(["-f", "lavfi", "-i", "gradients=size=900x900", "-frames:v", "1"], workdir / f"visual_{index}.png")

    monkeypatch.setattr(tts, "synthesize", fake_tts)
    monkeypatch.setattr(visuals, "choose_source", lambda *a: "pexels")
    monkeypatch.setattr(visuals, "fetch", fake_fetch)
    monkeypatch.setattr(pipeline.llm, "generate", lambda req, cfg: Script.model_validate(SCRIPT))


def video_info(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-of", "json", str(path)],
                         capture_output=True, text=True, check=True).stdout
    return {s["codec_type"]: s for s in json.loads(out)["streams"]}


@pytest.mark.parametrize("fmt", ["9:16", "16:9"])
def test_render(client, fakes, fmt):
    logo = media(["-f", "lavfi", "-i", "color=c=red:size=200x80", "-frames:v", "1"], config.STORAGE / "l.png")
    assert client.post("/api/settings/logo", files={"file": ("l.png", logo.read_bytes(), "image/png")}).status_code == 200
    settings_store.save({"caption_engine": "tts"})
    job = client.post("/api/jobs", json={"format": fmt, "topic": "habits", "duration": 30}).json()
    pipeline.handle({"kind": "render", "job_id": job["id"]})
    done = client.get(f"/api/jobs/{job['id']}").json()
    assert done["status"] == "done", done["error"]
    streams = video_info(config.RENDERS / job["id"] / "final.mp4")
    assert (streams["video"]["width"], streams["video"]["height"]) == config.SIZES[fmt]
    assert streams["video"]["r_frame_rate"] == "30/1"
    assert abs(float(streams["video"]["duration"]) - float(streams["audio"]["duration"])) < 0.2
    if fmt == "16:9":  # the Instagram auto-crop, with real FFmpeg
        workdir = config.RENDERS / job["id"]
        ig = workdir / "instagram.mp4"
        ffmpeg.finalize(workdir / "video.mp4", workdir / "voice.wav", workdir / "subs_ig.ass", ig,
                        (1080, 1920), crop_from_wide=True, **publisher.logo_options(settings_store.load()))
        cropped = video_info(ig)["video"]
        assert (cropped["width"], cropped["height"]) == (1080, 1920)
    assert client.get(done["video_url"], headers={"Range": "bytes=0-10"}).status_code == 206


def test_secrets_are_masked_and_preserved(client):
    client.put("/api/settings", json={"pexels_api_key": "abc123"})
    values = client.get("/api/settings").json()["values"]
    assert values["pexels_api_key"] == settings_store.MASK
    client.put("/api/settings", json={"pexels_api_key": settings_store.MASK})
    assert settings_store.load()["pexels_api_key"] == "abc123"


def test_guards(client):
    assert client.put("/api/settings", json={}, headers={"Origin": "https://evil.example"}).status_code == 403
    assert client.get("/api/health", headers={"Host": "evil.example"}).status_code == 400
    assert client.put("/api/settings", json={"logo_opacity": "5"}).status_code == 422
    assert client.post("/api/settings/logo", files={"file": ("x.png", b"nope", "image/png")}).status_code == 415


def test_youtube_body():
    script = Script.model_validate(SCRIPT)
    short = youtube.build_body(script, True, "public", True)
    wide = youtube.build_body(script, False, "public", False)
    assert "#Shorts" in short["snippet"]["title"] and "#Shorts" in short["snippet"]["description"]
    assert "Shorts" not in json.dumps(wide)


def test_workflow_injection():
    wf = visuals.fill_workflow(settings_store.DEFAULT_WORKFLOW, 'a "quoted" sky', 1080, 1920, 7)
    assert wf["5"]["inputs"]["width"] == 1080 and wf["5"]["inputs"]["height"] == 1920
    assert wf["6"]["inputs"]["text"] == 'a "quoted" sky'


@pytest.mark.parametrize("fmt,duration,endpoint", [("9:16", 40, "video_reels"), ("16:9", 200, "videos")])
def test_publish_to_meta(client, monkeypatch, fmt, duration, endpoint):
    calls = []

    def handler(request):
        path = request.url.path
        calls.append(path)
        assert "token" not in str(request.url)
        if path.endswith("/media"):
            return httpx.Response(200, json={"id": "container"})
        if path.endswith("/container"):
            return httpx.Response(200, json={"status_code": "FINISHED"})
        if path.endswith("/media_publish"):
            return httpx.Response(200, json={"id": "m1"})
        if path.endswith("/m1"):
            return httpx.Response(200, json={"permalink": "https://instagram.com/reel/x"})
        if path.endswith("/video_reels"):
            return httpx.Response(200, json={"video_id": "v1", "upload_url": "https://rupload.facebook.com/video-upload/v1"})
        if path.endswith("/videos"):
            return httpx.Response(200, json={"id": "v1"})
        if path.endswith("/v1") and request.method == "GET":
            return httpx.Response(200, json={"status": {"video_status": "ready"}, "permalink_url": "/reel/v1"})
        return httpx.Response(200, json={"success": True})

    monkeypatch.setattr(net, "transport", httpx.MockTransport(handler))
    monkeypatch.setattr(meta, "POLL_SECONDS", 0)
    deleted = []
    monkeypatch.setattr(r2, "upload", lambda path, cfg: (path.name, f"https://cdn.example/{path.name}"))
    monkeypatch.setattr(r2, "delete", lambda key, cfg: deleted.append(key))
    monkeypatch.setattr(ffmpeg, "finalize", lambda video, audio, subs, dest, *a, **k: dest.parent.mkdir(exist_ok=True) or dest.write_bytes(b"x"))
    settings_store.save({k: "x" for k in ("ig_user_id", "ig_access_token", "fb_page_id", "fb_access_token",
                                          "r2_endpoint", "r2_access_key", "r2_secret_key", "r2_bucket", "r2_public_url")})
    job = client.post("/api/jobs", json={"format": fmt, "topic": "habits"}).json()
    pipeline.update_job(job["id"], script=SCRIPT, duration=duration, status="done")
    publisher.publish(job["id"], config.RENDERS / job["id"], ["instagram", "facebook"], "crop")
    results = get_job(job["id"]).results
    assert results["instagram"]["status"] == results["facebook"]["status"] == "published", results
    assert any(c.endswith(f"/x/{endpoint}") for c in calls)
    assert deleted
    before = len(calls)
    publisher.publish(job["id"], config.RENDERS / job["id"], ["instagram", "facebook"], "crop")
    assert len(calls) == before  # no double posting


def test_settings_from_env(client, monkeypatch):
    monkeypatch.setenv("REELFLOW_YT_CLIENT_SECRET", " from-env ")
    assert settings_store.load()["yt_client_secret"] == "from-env"
    assert settings_store.public()["yt_client_secret"] == settings_store.MASK
    settings_store.save({"yt_client_secret": "saved"})  # the Settings page wins until the disk is wiped
    assert settings_store.load()["yt_client_secret"] == "saved"


def test_render_needs_password():
    import os
    import sys
    code = "import app.config as c; print(c.ALLOWED_HOSTS, c.FPS, c.SIZES)"
    env = {**os.environ, "RENDER": "true", "RENDER_EXTERNAL_HOSTNAME": "x.onrender.com", "LITE_MODE": "1"}
    run = lambda **extra: subprocess.run([sys.executable, "-c", code], env={**env, **extra}, capture_output=True,
                                         text=True, cwd=config.ROOT / "backend")
    assert "Set APP_PASSWORD" in run().stderr
    out = run(APP_PASSWORD="pw").stdout
    assert "x.onrender.com" in out and "24" in out and "(720, 1280)" in out


def llm_cfg(**values):
    return {**settings_store.DEFAULTS, "llm_api_key": "k", **values}


@pytest.mark.parametrize("provider,extra,url", [
    ("openai", {}, "https://api.openai.com/v1/chat/completions"),
    ("gemini", {}, "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"),
    ("custom", {"llm_base_url": "https://llm.example/v1/", "llm_model": "m"}, "https://llm.example/v1/chat/completions"),
])
def test_chat_providers(monkeypatch, provider, extra, url):
    seen = []

    def handler(request):
        seen.append((str(request.url), json.loads(request.content)))
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(SCRIPT)}}]})

    monkeypatch.setattr(net, "transport", httpx.MockTransport(handler))
    script = llm.generate(JobRequest(topic="habits"), llm_cfg(llm_provider=provider, **extra))
    assert script.title == "Small steps" and seen[0][0] == url
    assert ("temperature" in seen[0][1]) == (provider != "openai")


def claude_with(monkeypatch, status, *events):
    import anthropic
    import httpx2
    seen = []

    def handler(request):
        seen.append(json.loads(request.content))
        if status != 200:
            return httpx2.Response(status, json={"type": "error", "error": {"type": "e", "message": "bad"}})
        body = "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events)
        return httpx2.Response(200, headers={"content-type": "text/event-stream"}, text=body)

    monkeypatch.setattr(llm, "claude_client", lambda key: anthropic.Anthropic(
        api_key=key, http_client=httpx2.Client(transport=httpx2.MockTransport(handler))))
    return seen


def claude_events(text, stop):
    message = {"id": "m", "type": "message", "role": "assistant", "model": "claude-opus-5-6", "content": [],
               "stop_reason": None, "stop_sequence": None, "usage": {"input_tokens": 1, "output_tokens": 1}}
    return [{"type": "message_start", "message": message},
            {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}},
            {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": text}},
            {"type": "content_block_stop", "index": 0},
            {"type": "message_delta", "delta": {"stop_reason": stop, "stop_sequence": None}, "usage": {"output_tokens": 5}},
            {"type": "message_stop"}]


def test_claude(monkeypatch):
    req, cfg = JobRequest(topic="habits"), llm_cfg(llm_provider="anthropic")
    seen = claude_with(monkeypatch, 200, *claude_events(json.dumps(SCRIPT), "end_turn"))
    assert llm.generate(req, cfg).title == "Small steps"
    assert seen[0]["model"] == "claude-opus-5-6" and seen[0]["fallbacks"] == "default"
    llm.generate(req, {**cfg, "llm_model": "claude-haiku-5-5"})
    assert "fallbacks" not in seen[1]
    claude_with(monkeypatch, 200, *claude_events("", "refusal"))
    with pytest.raises(RuntimeError, match="declined"):
        llm.generate(req, cfg)
    claude_with(monkeypatch, 401)
    with pytest.raises(RuntimeError, match="rejected the API key"):
        llm.generate(req, cfg)
