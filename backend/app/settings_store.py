"""Key/value settings. Secrets never leave the server: the API returns a mask."""
import json
import os

from .config import LITE_MODE
from .db import Session, Setting

MASK = "********"

DEFAULT_MODELS = {
    "openrouter": "openrouter/free",
    "groq": "openai/gpt-oss-120b",
    "gemini": "gemini-flash-latest",
    "openai": "gpt-6-luna",
    "anthropic": "claude-opus-5-6",
}

# Text-to-image graph in ComfyUI "API format". Change ckpt_name to a model you have.
DEFAULT_WORKFLOW = json.dumps(
    {
        "4": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": "sd_xl_base_1.0.safetensors"}},
        "5": {"class_type": "EmptyLatentImage", "inputs": {"width": "{{width}}", "height": "{{height}}", "batch_size": 1}},
        "6": {"class_type": "CLIPTextEncode", "inputs": {"text": "{{prompt}}", "clip": ["4", 1]}},
        "7": {"class_type": "CLIPTextEncode", "inputs": {"text": "text, watermark, logo, blurry, low quality", "clip": ["4", 1]}},
        "3": {"class_type": "KSampler", "inputs": {"seed": "{{seed}}", "steps": 25, "cfg": 7, "sampler_name": "euler", "scheduler": "normal", "denoise": 1, "model": ["4", 0], "positive": ["6", 0], "negative": ["7", 0], "latent_image": ["5", 0]}},
        "8": {"class_type": "VAEDecode", "inputs": {"samples": ["3", 0], "vae": ["4", 2]}},
        "9": {"class_type": "SaveImage", "inputs": {"filename_prefix": "reelflow", "images": ["8", 0]}},
    },
    indent=2,
)

DEFAULTS: dict[str, str] = {
    "llm_provider": "openrouter",
    "llm_api_key": "",
    "llm_model": "",
    "llm_base_url": "",
    "comfyui_url": "",
    "comfyui_workflow": DEFAULT_WORKFLOW,
    "pexels_api_key": "",
    "logo_file": "",
    "logo_position": "top-right",
    "logo_opacity": "80",
    "logo_scale": "15",
    "caption_engine": "tts" if LITE_MODE else "whisper",
    "whisper_model": "base",
    "r2_endpoint": "",
    "r2_access_key": "",
    "r2_secret_key": "",
    "r2_bucket": "",
    "r2_public_url": "",
    "ig_user_id": "",
    "ig_access_token": "",
    "fb_page_id": "",
    "fb_access_token": "",
    "yt_client_id": "",
    "yt_client_secret": "",
    "yt_refresh_token": "",
    "yt_privacy": "public",
    "ai_disclosure": "true",
}

SECRETS = {
    "llm_api_key", "pexels_api_key", "r2_access_key", "r2_secret_key",
    "ig_access_token", "fb_access_token", "yt_client_secret", "yt_refresh_token",
}


def from_env() -> dict[str, str]:
    """REELFLOW_PEXELS_API_KEY etc.: for hosts whose disk is wiped on restart."""
    return {k: v.strip() for k in DEFAULTS if k != "logo_file" and (v := os.getenv(f"REELFLOW_{k.upper()}"))}


def load() -> dict[str, str]:
    with Session() as s:
        stored = {row.key: row.value for row in s.query(Setting).all()}
    return {**DEFAULTS, **from_env(), **{k: v for k, v in stored.items() if k in DEFAULTS}}


def public() -> dict[str, str]:
    return {k: (MASK if k in SECRETS and v else v) for k, v in load().items()}


def save(values: dict[str, str]) -> None:
    with Session.begin() as s:
        for key, value in values.items():
            if key not in DEFAULTS or (key in SECRETS and value == MASK):
                continue
            s.merge(Setting(key=key, value=value.strip()))


def model_for(cfg: dict) -> str:
    return cfg["llm_model"] or DEFAULT_MODELS.get(cfg["llm_provider"], "")


def missing_for(platform: str, cfg: dict) -> list[str]:
    needs = {
        "youtube": ["yt_client_id", "yt_client_secret", "yt_refresh_token"],
        "instagram": ["ig_user_id", "ig_access_token"],
        "facebook": ["fb_page_id", "fb_access_token"],
    }[platform]
    if platform != "youtube":
        needs += ["r2_endpoint", "r2_access_key", "r2_secret_key", "r2_bucket", "r2_public_url"]
    return [k for k in needs if not cfg.get(k)]
