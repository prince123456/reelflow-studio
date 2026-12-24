"""Accounts: email + password, with a random session token in an HttpOnly cookie."""
import hashlib
import hmac
import os
import re
import secrets
import threading
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone

from fastapi import Cookie, HTTPException, Request, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.exc import IntegrityError

from .db import Login, Session, User

COOKIE = "reelflow_session"
SESSION_DAYS = 30
SCRYPT = {"n": 2**14, "r": 8, "p": 5}
_hashing = threading.Semaphore(1)  # each hash needs 16 MB; never run many at once on a small server


class Credentials(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(min_length=8, max_length=200)

    @field_validator("email")
    @classmethod
    def check_email(cls, value: str) -> str:
        value = value.strip().lower()
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", value):
            raise ValueError("Enter a valid email address")
        return value


class Limiter:
    """In-memory: enough for the single process this app runs as."""

    def __init__(self, limit: int, seconds: int):
        self.limit, self.seconds, self.hits, self.lock = limit, seconds, defaultdict(deque), threading.Lock()

    def hit(self, key: str) -> None:
        now = time.monotonic()
        with self.lock:
            for old in [k for k, q in self.hits.items() if not q or q[-1] < now - self.seconds]:
                del self.hits[old]
            queue = self.hits[key]
            while queue and queue[0] < now - self.seconds:
                queue.popleft()
            if len(queue) >= self.limit:
                raise HTTPException(429, "Too many attempts. Wait a few minutes and try again.")
            queue.append(now)

    def clear(self, key: str) -> None:
        with self.lock:
            self.hits.pop(key, None)


login_limit = Limiter(10, 900)  # per email
register_limit = Limiter(30, 3600)  # for the whole site


def hash_password(password: str, salt: bytes | None = None) -> str:
    salt = salt or os.urandom(16)
    with _hashing:
        digest = hashlib.scrypt(password.encode(), salt=salt, dklen=32, maxmem=64 * 1024 * 1024, **SCRYPT)
    return f"{salt.hex()}${digest.hex()}"


def password_ok(password: str, stored: str) -> bool:
    return hmac.compare_digest(hash_password(password, bytes.fromhex(stored.split("$")[0])), stored)


NO_USER = f"{'00' * 16}${'00' * 32}"  # hashing against it keeps timing equal for unknown emails


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def start_session(user_id: str, request: Request, response: Response) -> None:
    token = secrets.token_urlsafe(32)
    with Session.begin() as s:
        s.query(Login).filter(Login.expires_at < _now()).delete()
        s.add(Login(token_hash=_digest(token), user_id=user_id, expires_at=_now() + timedelta(days=SESSION_DAYS)))
    https = request.headers.get("x-forwarded-proto", request.url.scheme).split(",")[0].strip() == "https"
    response.set_cookie(COOKIE, token, max_age=SESSION_DAYS * 86400, httponly=True, samesite="lax", secure=https)


def register(creds: Credentials) -> User:
    register_limit.hit("all")
    user = User(id=secrets.token_hex(16), email=creds.email, password_hash=hash_password(creds.password))
    try:
        with Session.begin() as s:
            s.add(user)
    except IntegrityError:
        raise HTTPException(409, "An account with this email already exists. Log in instead.") from None
    return user


def login(creds: Credentials) -> User:
    login_limit.hit(creds.email)
    with Session() as s:
        user = s.query(User).filter(User.email == creds.email).one_or_none()
    if not password_ok(creds.password, user.password_hash if user else NO_USER) or not user:
        raise HTTPException(401, "Wrong email or password.")
    login_limit.clear(creds.email)
    return user


def logout(token: str | None) -> None:
    if token:
        with Session.begin() as s:
            s.query(Login).filter(Login.token_hash == _digest(token)).delete()


def current_user(reelflow_session: str | None = Cookie(None)) -> User:
    if reelflow_session:
        with Session() as s:
            row = s.get(Login, _digest(reelflow_session))
            if row and row.expires_at > _now():
                user = s.get(User, row.user_id)
                if user:
                    return user
    raise HTTPException(401, "Log in to continue.")
