"""Environment configuration, read once from the process environment and an optional .env."""
import os
import secrets
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def _load_env_file() -> None:
    path = ROOT / ".env"
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip())


_load_env_file()
_ephemeral_secret = secrets.token_hex(32)


def env(name: str, default: str = "") -> str:
    return os.environ.get(name) or default


def data_dir() -> Path:
    return Path(env("RECONCILIATION_DATA_DIR", str(ROOT / "data")))


def runtime_dir() -> Path:
    path = Path(env("RECONCILIATION_RUNTIME_DIR", str(data_dir() / "runtime")))
    path.mkdir(parents=True, exist_ok=True)
    return path


def database_url() -> str:
    return env("DATABASE_URL", f"sqlite:///{(runtime_dir() / 'reconciliation.db').as_posix()}")


def secret_key() -> str:
    return env("RECONCILIATION_SECRET_KEY", _ephemeral_secret)


def is_development() -> bool:
    return env("RECONCILIATION_ENV", "development") == "development"
