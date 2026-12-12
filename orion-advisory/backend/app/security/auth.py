"""scrypt password hashing and signed, expiring bearer tokens (standard library only)."""
import base64
import hashlib
import hmac
import json
import secrets
import time

from ..configuration import settings
from ..models import entities as m

TOKEN_SECONDS = 8 * 3600
N, R, P = 2**14, 8, 1


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=N, r=R, p=P)
    return f"scrypt${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        _, salt, digest = stored.split("$")
        actual = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=N, r=R, p=P)
        return hmac.compare_digest(actual.hex(), digest)
    except ValueError:
        return False


def _sign(body: bytes) -> str:
    return hmac.new(settings.secret_key().encode(), body, hashlib.sha256).hexdigest()


def issue_token(username: str) -> str:
    body = base64.urlsafe_b64encode(json.dumps({"u": username, "exp": int(time.time()) + TOKEN_SECONDS}).encode())
    return f"{body.decode()}.{_sign(body)}"


def read_token(token: str) -> str | None:
    try:
        body, signature = token.split(".")
        if not hmac.compare_digest(signature, _sign(body.encode())):
            return None
        data = json.loads(base64.urlsafe_b64decode(body))
        return data["u"] if data["exp"] > time.time() else None
    except (ValueError, KeyError):
        return None


def roles_of(session, user_id) -> list[str]:
    user = session.get(m.User, user_id)
    return ["ANALYST"] if user is not None and user.active else []
