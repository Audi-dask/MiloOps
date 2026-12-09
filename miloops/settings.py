import json
import os
import sqlite3
from contextlib import closing
from enum import StrEnum
from pathlib import Path
from urllib.parse import urlsplit

from pydantic import BaseModel, Field, field_validator


class Source(StrEnum):
    PROMETHEUS = "prometheus"
    PYROSCOPE = "pyroscope"
    LOKI = "loki"
    LLM = "llm"


class Auth(StrEnum):
    NONE = "none"
    BEARER = "bearer"
    BASIC = "basic"


class ConnectionSettings(BaseModel):
    url: str = Field(max_length=2048)
    auth: Auth = Auth.NONE
    username: str = Field(default="", max_length=256)
    secret: str = Field(default="", max_length=4096)
    tenant: str = Field(default="", max_length=256)
    model: str = Field(default="", max_length=256)
    timeout: int = Field(default=10, ge=1, le=30)

    def request_auth(self) -> tuple[dict[str, str], tuple[str, str] | None]:
        if self.auth == Auth.BEARER:
            return {"Authorization": f"Bearer {self.secret}"}, None
        if self.auth == Auth.BASIC:
            return {}, (self.username, self.secret)
        return {}, None

    @field_validator("url")
    @classmethod
    def validate_url(cls, value: str) -> str:
        value = value.strip().rstrip("/")
        try:
            parsed = urlsplit(value)
            port = parsed.port
        except ValueError as exc:
            raise ValueError("请输入有效的服务地址") from exc
        if (
            parsed.scheme not in {"http", "https"}
            or not parsed.hostname
            or parsed.username is not None
            or parsed.query
            or parsed.fragment
            or port == 0
            or any(char.isspace() or ord(char) < 32 for char in value)
        ):
            raise ValueError("请输入不含凭据、查询参数或片段的 HTTP/HTTPS 地址")
        return value

    @field_validator("secret", "username", "tenant", "model")
    @classmethod
    def validate_text(cls, value: str) -> str:
        if any(ord(char) < 32 or ord(char) == 127 for char in value):
            raise ValueError("配置值不能包含控制字符")
        return value


class SettingsError(ValueError):
    pass


class ConnectionStore:
    def __init__(self, path: Path) -> None:
        self.path = path
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        try:
            descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            pass
        else:
            os.close(descriptor)
        with closing(sqlite3.connect(path)) as db, db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS connections "
                "(source TEXT PRIMARY KEY, settings TEXT NOT NULL)"
            )

    def list_public(self) -> dict[str, dict]:
        with closing(sqlite3.connect(self.path)) as db:
            rows = db.execute("SELECT source, settings FROM connections").fetchall()
        return {
            source: public_settings(ConnectionSettings.model_validate_json(settings))
            for source, settings in rows
        }

    def get(self, source: Source) -> ConnectionSettings | None:
        with closing(sqlite3.connect(self.path)) as db:
            return self._get(db, source)

    @staticmethod
    def _get(db: sqlite3.Connection, source: Source) -> ConnectionSettings | None:
        row = db.execute(
            "SELECT settings FROM connections WHERE source = ?", (source,)
        ).fetchone()
        return ConnectionSettings.model_validate_json(row[0]) if row else None

    def save(self, source: Source, settings: ConnectionSettings) -> dict:
        if source == Source.LLM and not settings.model.strip():
            raise SettingsError("请填写 LLM 模型名")
        if settings.auth == Auth.BASIC and not settings.username.strip():
            raise SettingsError("请填写 Basic Auth 用户名")

        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            previous = self._get(db, source)
            if settings.auth == Auth.NONE:
                settings.secret = ""
            elif not settings.secret:
                if (
                    not previous
                    or previous.url != settings.url
                    or previous.auth != settings.auth
                    or previous.username != settings.username
                    or not previous.secret
                ):
                    raise SettingsError("请填写 Token 或密码")
                settings.secret = previous.secret

            db.execute(
                "INSERT INTO connections (source, settings) VALUES (?, ?) "
                "ON CONFLICT(source) DO UPDATE SET settings = excluded.settings",
                (source, json.dumps(settings.model_dump(mode="json"), ensure_ascii=False)),
            )
        return public_settings(settings)


def public_settings(settings: ConnectionSettings) -> dict:
    return {
        **settings.model_dump(mode="json", exclude={"secret"}),
        "has_secret": bool(settings.secret),
    }
