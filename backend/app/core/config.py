"""Application settings.

All values can be overridden with ``AS_``-prefixed environment variables
(``AS_DATA_DIR``, ``AS_SECRET_KEY`` ...).  Defaults keep the app runnable
straight from a checkout without any configuration.
"""

from __future__ import annotations

import secrets
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="AS_",
        env_file=str(BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "alist-strm"
    version: str = "0.2.8"
    debug: bool = False
    host: str = "0.0.0.0"
    port: int = 5000

    data_dir: Path = BACKEND_DIR / "data"
    strm_root: Path = BACKEND_DIR / "strm"
    log_dir: Path = BACKEND_DIR / "logs"
    frontend_dist: Path = BACKEND_DIR.parent / "frontend" / "dist"

    secret_key: str = ""
    cookie_secure: bool = False
    setup_token: str = ""
    session_cookie: str = "as_session"
    session_max_age: int = 7 * 24 * 3600
    max_concurrent_runs: int = 2
    bcrypt_rounds: int = 10
    tz: str = "Asia/Shanghai"
    enable_scheduler: bool = True
    update_url: str = ""

    # Optional bootstrap admin, mainly for containers.  When set, the setup
    # screen is skipped and the account is created on first start.
    admin_username: str | None = None
    admin_password: str | None = None

    @property
    def db_path(self) -> Path:
        return self.data_dir / "config.db"

    def ensure_dirs(self) -> None:
        for directory in (self.data_dir, self.strm_root, self.log_dir):
            directory.mkdir(parents=True, exist_ok=True)

    def resolve_secret_key(self) -> str:
        """Return a stable signing key, generating one on first start.

        Never hardcode the key: the old project shipped a literal secret, which
        allowed session forgery (see PLAN.md §2.3).
        """
        if self.secret_key:
            return self.secret_key
        self.ensure_dirs()
        key_file = self.data_dir / "secret.key"
        if key_file.exists():
            value = key_file.read_text(encoding="utf-8").strip()
            if value:
                return value
        value = secrets.token_urlsafe(48)
        _atomic_write_secret(key_file, value)
        return value

    def resolve_setup_token(self) -> str:
        """One-time token for the first-run setup screen.

        ``AS_SETUP_TOKEN`` wins; otherwise a token is generated and persisted
        with 0600 permissions so a random LAN visitor cannot claim the admin
        account before the owner does.
        """
        if self.setup_token:
            return self.setup_token
        self.ensure_dirs()
        token_file = self.data_dir / "setup_token"
        if token_file.exists():
            value = token_file.read_text(encoding="utf-8").strip()
            if value:
                return value
        value = secrets.token_urlsafe(24)
        _atomic_write_secret(token_file, value)
        return value


def _atomic_write_secret(path: Path, value: str) -> None:
    import os
    import tempfile

    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(value)
        os.chmod(tmp_name, 0o600)
        os.replace(tmp_name, path)
    finally:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
