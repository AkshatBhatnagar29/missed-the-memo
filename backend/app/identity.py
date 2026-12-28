"""Signed seat tokens. Any node can verify one without a lookup, and no accounts are needed."""

import hashlib
import hmac
import secrets

CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ"  # No I, L or O: they are misread off a projector.


def new_code() -> str:
    return "".join(secrets.choice(CODE_ALPHABET) for _ in range(5))


def new_player_id() -> str:
    return "p" + secrets.token_hex(8)


def _sign(key: str, scope: str, player_id: str) -> str:
    return hmac.new(key.encode(), f"{scope}.{player_id}".encode(), hashlib.sha256).hexdigest()


def scope_of(code: str) -> str:
    """Tables are named <tournament>-<stage>-<n>, so one tournament token opens all of its tables."""
    return code.split("-")[0]


def issue(key: str, code: str, player_id: str) -> str:
    return f"{player_id}.{_sign(key, scope_of(code), player_id)}"


def verify(key: str, code: str, token: str | None) -> str | None:
    player_id, _, signature = (token or "").partition(".")
    if player_id and hmac.compare_digest(signature.encode(), _sign(key, scope_of(code), player_id).encode()):
        return player_id
    return None
