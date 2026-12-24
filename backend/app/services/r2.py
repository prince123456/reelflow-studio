"""Cloudflare R2 (S3 API) used as a temporary public host for Meta to fetch from."""
import uuid
from pathlib import Path

import boto3
from botocore.config import Config

from . import net


def _client(cfg: dict):
    net.check_url(cfg["r2_endpoint"])
    return boto3.client(
        "s3", endpoint_url=cfg["r2_endpoint"].rstrip("/"), aws_access_key_id=cfg["r2_access_key"],
        aws_secret_access_key=cfg["r2_secret_key"], region_name="auto",
        config=Config(signature_version="s3v4", retries={"max_attempts": 3}))


def upload(path: Path, cfg: dict) -> tuple[str, str]:
    key = f"reelflow/{uuid.uuid4().hex}.mp4"  # unguessable
    _client(cfg).upload_file(str(path), cfg["r2_bucket"], key, ExtraArgs={"ContentType": "video/mp4"})
    return key, f"{cfg['r2_public_url'].rstrip('/')}/{key}"


def delete(key: str, cfg: dict) -> None:
    _client(cfg).delete_object(Bucket=cfg["r2_bucket"], Key=key)
