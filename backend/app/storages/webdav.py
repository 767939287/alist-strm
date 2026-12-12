"""WebDAV adapter using httpx PROPFIND (replaces the unmaintained easywebdav)."""

from __future__ import annotations

import posixpath
from datetime import datetime
from email.utils import parsedate_to_datetime
from typing import Any, AsyncIterator
from urllib.parse import quote, unquote, urlparse

import httpx

from .base import Entry, StorageAdapter, StorageError, join_path

_PROPFIND_BODY = (
    '<?xml version="1.0" encoding="utf-8"?>'
    '<d:propfind xmlns:d="DAV:"><d:prop>'
    "<d:resourcetype/><d:getcontentlength/><d:getlastmodified/>"
    "</d:prop></d:propfind>"
)


def _localname(tag: str) -> str:
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


class WebDAVAdapter(StorageAdapter):
    kind = "webdav"

    def __init__(self, config: dict[str, Any]):
        super().__init__(config)
        self.base = str(self.config.get("url") or "").rstrip("/")
        if not self.base:
            raise StorageError("WebDAV 地址未配置")
        self.username = str(self.config.get("username") or "")
        self.password = str(self.config.get("password") or "")
        self.embed_auth = bool(self.config.get("embed_auth", False))
        self._base_path = urlparse(self.base).path.rstrip("/")
        verify = self.config.get("verify_ssl", True)
        self._client = httpx.AsyncClient(
            timeout=httpx.Timeout(30.0, connect=10.0),
            verify=verify,
            follow_redirects=True,
        )

    async def aclose(self) -> None:
        await self._client.aclose()

    def _url(self, path: str) -> str:
        path = path or "/"
        return f"{self.base}/{quote(path.lstrip('/'), safe='/')}"

    def _auth(self) -> tuple[str, str] | None:
        return (self.username, self.password) if self.username or self.password else None

    async def _propfind(self, path: str, depth: str) -> httpx.Response:
        try:
            response = await self._client.request(
                "PROPFIND",
                self._url(path),
                headers={"Depth": depth, "Content-Type": "application/xml; charset=utf-8"},
                content=_PROPFIND_BODY.encode("utf-8"),
                auth=self._auth(),
            )
        except httpx.HTTPError as exc:
            raise StorageError(f"WebDAV 请求失败: {exc}") from exc
        if response.status_code not in (207, 200):
            raise StorageError(f"WebDAV HTTP {response.status_code}: {response.text[:200]}")
        return response

    async def test(self) -> dict[str, Any]:
        await self._propfind("/", "0")
        return {"driver": self.kind, "url": self.base}

    async def list(self, path: str, refresh: bool = False) -> list[Entry]:
        response = await self._propfind(path, "1")
        try:
            import xml.etree.ElementTree as ET

            root = ET.fromstring(response.text)
        except ET.ParseError as exc:
            raise StorageError(f"WebDAV 返回的 XML 无法解析: {exc}") from exc

        entries: list[Entry] = []
        requested = path.rstrip("/") or "/"
        for node in root:
            if _localname(node.tag) != "response":
                continue
            href = ""
            props: dict[str, Any] = {}
            is_dir = False
            for child in node:
                name = _localname(child.tag)
                if name == "href":
                    href = (child.text or "").strip()
                elif name == "propstat":
                    for prop in child:
                        if _localname(prop.tag) != "prop":
                            continue
                        for item in prop:
                            item_name = _localname(item.tag)
                            if item_name == "resourcetype":
                                is_dir = any(_localname(x.tag) == "collection" for x in item)
                            elif item_name == "getcontentlength":
                                props["size"] = int((item.text or "0") or 0)
                            elif item_name == "getlastmodified":
                                props["modified"] = item.text
            if not href:
                continue
            href_path = unquote(urlparse(href).path)
            rel = href_path
            if self._base_path and rel.startswith(self._base_path):
                rel = rel[len(self._base_path):]
            rel = "/" + rel.strip("/")
            if rel.rstrip("/") in {requested, ""}:
                continue
            name = posixpath.basename(rel.rstrip("/"))
            if not name:
                continue
            modified = None
            if props.get("modified"):
                try:
                    modified = parsedate_to_datetime(props["modified"]).timestamp()
                except (TypeError, ValueError):
                    modified = None
            entries.append(
                Entry(
                    name=name,
                    path=join_path(requested, name),
                    is_dir=is_dir,
                    size=int(props.get("size") or 0),
                    modified=modified,
                )
            )
        return entries

    def direct_url(self, path: str, sign: str = "") -> str:
        url = self._url(path)
        if self.embed_auth and (self.username or self.password):
            parsed = urlparse(url)
            auth = f"{quote(self.username, safe='')}:{quote(self.password, safe='')}"
            url = parsed._replace(netloc=f"{auth}@{parsed.netloc}").geturl()
        return url

    async def resolve(self, path: str) -> str:
        return self.direct_url(path)

    async def mkdir(self, path: str) -> None:
        response = await self._client.request("MKCOL", self._url(path), auth=self._auth())
        if response.status_code not in (200, 201, 405):
            raise StorageError(f"WebDAV 新建目录失败: HTTP {response.status_code}")

    def _destination(self, source: str, target_path: str) -> str:
        parsed = urlparse(self._url(source))
        return f"{parsed.scheme}://{parsed.netloc}{self._url(target_path)}"

    async def _move(self, source: str, target: str) -> None:
        response = await self._client.request(
            "MOVE",
            self._url(source),
            headers={"Destination": self._destination(source, target), "Overwrite": "T"},
            auth=self._auth(),
        )
        if response.status_code not in (200, 201, 204):
            raise StorageError(f"WebDAV 移动失败: HTTP {response.status_code}")

    async def rename(self, path: str, new_name: str) -> None:
        parent = posixpath.dirname(path.rstrip("/")) or "/"
        await self._move(path, posixpath.join(parent, new_name))

    async def move(self, path: str, destination: str) -> None:
        await self._move(path, posixpath.join(destination, posixpath.basename(path.rstrip("/"))))

    async def remove(self, path: str) -> None:
        response = await self._client.request("DELETE", self._url(path), auth=self._auth())
        if response.status_code not in (200, 202, 204):
            raise StorageError(f"WebDAV 删除失败: HTTP {response.status_code}")

    async def download(self, path: str) -> AsyncIterator[bytes]:
        try:
            async with self._client.stream("GET", self._url(path), auth=self._auth()) as response:
                if response.status_code >= 400:
                    raise StorageError(f"WebDAV 下载失败: HTTP {response.status_code}")
                async for chunk in response.aiter_bytes(64 * 1024):
                    yield chunk
        except httpx.HTTPError as exc:
            raise StorageError(f"WebDAV 下载失败: {exc}") from exc


def _unused(_: datetime) -> None:  # pragma: no cover - keeps datetime import meaningful
    return None
