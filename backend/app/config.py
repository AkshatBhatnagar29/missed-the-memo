import logging
import os
import secrets
from dataclasses import dataclass

log = logging.getLogger("memo")


@dataclass(frozen=True)
class Config:
    redis_url: str | None
    secret_key: str
    static_dir: str | None
    time_scale: float


def load() -> Config:
    redis_url = os.getenv("REDIS_URL") or None
    secret = os.getenv("SECRET_KEY")
    if not secret:
        if redis_url:
            raise RuntimeError("SECRET_KEY must be set when REDIS_URL is, so every node accepts the same tokens.")
        secret = secrets.token_hex(32)
        log.warning("SECRET_KEY not set: players will be signed out when the server restarts.")
    return Config(
        redis_url=redis_url,
        secret_key=secret,
        static_dir=os.getenv("STATIC_DIR") or None,
        # Shortens every timer. For automated tests and quick demos only.
        time_scale=float(os.getenv("TIME_SCALE", "1")),
    )
