"""OpenList / AList v3 adapter.

Auth follows OpenList's middleware: the ``Authorization`` header is compared
verbatim against the admin token (no ``Bearer`` prefix). Username/password
login uses ``/api/auth/login`` and the returned JWT is also sent raw.
"""

from __future__ import annotations

import posixpath
from datetime import datetime
from typing import Any, AsyncIterator
from urllib.parse import quote

import httpx

from app.core.signing import canonical_path

from .base import Entry, StorageAdapter, StorageError, join_path


def _timestamp(value: str | None) -> float | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


class OpenListAdapter(StorageAdapter):
    kind = "openlist"

    def __init__(self, config: dict[str, Any]):
        super().__init__(config)
        self.base = str(self.config.get("url") or "").rstrip("/")
        if not self.base:
            raise StorageError("OpenList 地址未配置")
        self._token = str(self.config.get("token") or "")
        self._username = str(self.config.get("username") or "")
        self._password = str(self.config.get("password") or "")
        self._replace_base = str(self.config.get("replace_base") or "").rstrip("/")
        self._raw_url = bool(self.config.get("raw_url", False))
        self._page_size = int(self.config.get("page_size") or 200)
        verify = self.config.get("verify_ssl", True)
        self._client = httpx.AsyncClient(
            timeout=httpx.Timeout(30.0, connect=10.0),
            verify=verify,
            follow_redirects=False,
        )

    async def aclose(self) -> None:
        await self._client.aclose()

    async def _login(self) -> None:
        if not (self._username and self._password):
            return
        try:
            response = await self._client.post(
                f"{self.base}/api/auth/login",
                json={"username": self._username, "password": self._password},
            )
        except httpx.HTTPError as exc:
            raise StorageError(f"OpenList 登录失败: {exc}") from exc
        if response.status_code != 200:
            raise StorageError(f"OpenList 登录失败: HTTP {response.status_code}")
        payload = response.json()
        token = (payload.get("data") or {}).get("token")
        if not token:
            raise StorageError(f"OpenList 登录失败: {payload.get('message') or '无 token'}")
        self._token = token

    async def _headers(self) -> dict[str, str]:
        if not self._token:
            await self._login()
        return {"Authorization": self._token} if self._token else {}

    async def _request(
        self,
        method: str,
        path: str,
        *,
        json: dict[str, Any] | None = None,
        retry_auth: bool = True,
    ) -> Any:
        url = f"{self.base}{path}"
        headers = await self._headers()
        try:
            response = await self._client.request(method, url, json=json, headers=headers)
        except httpx.HTTPError as exc:
            raise StorageError(f"OpenList 请求失败: {exc}") from exc

        if response.status_code == 401 and retry_auth and self._username and self._password:
            self._token = ""
            await self._login()
            return await self._request(method, path, json=json, retry_auth=False)

        if response.status_code >= 400:
            raise StorageError(f"OpenList HTTP {response.status_code}: {response.text[:200]}")

        try:
            payload = response.json()
        except ValueError as exc:
            raise StorageError("OpenList 返回的不是 JSON") from exc
        if payload.get("code") not in (None, 200):
            raise StorageError(f"OpenList 错误: {payload.get('message') or payload.get('code')}")
        return payload.get("data")

    async def test(self) -> dict[str, Any]:
        entries = await self.list("/", refresh=False)
        return {"driver": self.kind, "url": self.base, "entries": len(entries)}

    async def list(self, path: str, refresh: bool = False) -> list[Entry]:
        path = path or "/"
        query_path = path
        if query_path.startswith("/dav"):
            query_path = query_path[4:] or "/"

        entries: list[Entry] = []
        page = 1
        while True:
            data = await self._request(
                "POST",
                "/api/fs/list",
                json={
                    "path": query_path,
                    "password": "",
                    "page": page,
                    "per_page": self._page_size,
                    "refresh": bool(refresh),
                },
            )
            data = data or {}
            content = data.get("content") or []
            for item in content:
                name = str(item.get("name") or "")
                if not name:
                    continue
                entries.append(
                    Entry(
                        name=name,
                        path=join_path(path if path != "/" else "/", name),
                        is_dir=bool(item.get("is_dir")),
                        size=int(item.get("size") or 0),
                        modified=_timestamp(item.get("modified")),
                        sign=str(item.get("sign") or ""),
                    )
                )

            total = data.get("total")
            has_more = data.get("has_more")
            if has_more is not None:
                if not has_more:
                    break
            elif total is not None:
                if page * self._page_size >= int(total):
                    break
            elif len(content) < self._page_size:
                break
            if not content:
                break
            page += 1
            if page > 5000:  # defensive; avoid endless pagination loops
                break
        return entries

    def _replace(self, url: str) -> str:
        if self._replace_base and url.startswith(self.base):
            return self._replace_base + url[len(self.base):]
        return url

    def direct_url(self, path: str, sign: str = "") -> str:
        quoted = quote(path if path.startswith("/") else f"/{path}", safe="/")
        url = f"{self.base}/d{quoted}"
        if sign:
            url += f"?sign={quote(sign, safe='')}"
        return self._replace(url)

    async def resolve(self, path: str) -> str:
        data = await self._request("POST", "/api/fs/get", json={"path": path, "password": ""})
        data = data or {}
        raw_url = str(data.get("raw_url") or "")
        if self._raw_url and raw_url:
            return raw_url
        return self.direct_url(path, str(data.get("sign") or ""))

    async def mkdir(self, path: str) -> None:
        await self._request("POST", "/api/fs/mkdir", json={"path": canonical_path(path)})

    async def rename(self, path: str, new_name: str) -> None:
        await self._request(
            "POST",
            "/api/fs/rename",
            json={"path": canonical_path(path), "name": new_name},
        )

    async def move(self, path: str, destination: str) -> None:
        path = canonical_path(path)
        parent, _, name = path.rpartition("/")
        await self._request(
            "POST",
            "/api/fs/move",
            json={"src_dir": parent or "/", "dst_dir": canonical_path(destination), "names": [name]},
        )

    async def remove(self, path: str) -> None:
        path = canonical_path(path)
        parent, _, name = path.rpartition("/")
        await self._request(
            "POST",
            "/api/fs/remove",
            json={"dir": parent or "/", "names": [name]},
        )

    async def download(self, path: str) -> AsyncIterator[bytes]:
        url = await self.resolve(path)
        headers = await self._headers()
        try:
            async with self._client.stream("GET", url, headers=headers, follow_redirects=True) as response:
                if response.status_code >= 400:
                    raise StorageError(f"下载失败: HTTP {response.status_code}")
                async for chunk in response.aiter_bytes(64 * 1024):
                    yield chunk
        except httpx.HTTPError as exc:
            raise StorageError(f"下载失败: {exc}") from exc


def normalise_openlist_path(path: str) -> str:
    """Expose a tiny helper for tests/UI path normalisation."""
    return posixpath.normpath(path or "/")
