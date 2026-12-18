"""Local auto-publishing accounts, job queue, and Lingtu CLI bridge."""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import subprocess
import time
import unicodedata
import uuid
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock
from typing import Any
from urllib.parse import urlparse
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from PIL import Image, UnidentifiedImageError

from cli_status import checked_cli


ALLOWED_AUTH_SOURCES = ("TIKTOK_SHOP_CREATOR", "TIKTOK_BUSINESS_ACCOUNT_API")
ALLOWED_IMAGE_MIMES = {
    "JPEG": "image/jpeg",
    "PNG": "image/png",
    "WEBP": "image/webp",
}
MAX_IMAGE_BYTES = 10 * 1024 * 1024
MAX_IMAGES = 15
SCHEDULE_WINDOW_SECONDS = 30 * 86400
ACTIVE_STATUSES = ("queued", "uploading", "submitting", "scheduled", "processing")
RESERVED_STATUSES = ("queued", "uploading", "submitting", "scheduled", "processing", "published", "unknown")


class PublishingError(Exception):
    def __init__(self, status_code: int, message: str, *, uncertain: bool = False):
        super().__init__(message)
        self.status_code = status_code
        self.message = message
        self.uncertain = uncertain


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _iso_utc(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _parse_iso(value: str | None) -> datetime | None:
    if not value:
        return None
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    if dt.tzinfo is None:
        return None
    return dt.astimezone(timezone.utc)


def _publication_time(value: Any) -> datetime | None:
    if value is None or value == "":
        return None
    try:
        if isinstance(value, (int, float)):
            ts = float(value)
            if ts > 1e12:
                ts /= 1000.0
            dt = datetime.fromtimestamp(ts, tz=timezone.utc)
        elif isinstance(value, str):
            text = value.strip()
            if text.isdigit():
                ts = float(text)
                if ts > 1e12:
                    ts /= 1000.0
                dt = datetime.fromtimestamp(ts, tz=timezone.utc)
            else:
                dt = _parse_iso(text)
                if dt is None:
                    return None
        else:
            return None
    except (ValueError, OSError, OverflowError):
        return None
    return dt if dt.year >= 2000 else None


def validate_time_zone(value: str) -> str:
    tz = (value or "").strip()
    if not tz or len(tz) > 100 or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_+/-]*", tz):
        raise PublishingError(422, "请选择有效的时区")
    try:
        ZoneInfo(tz)
    except ZoneInfoNotFoundError:
        raise PublishingError(422, "请选择有效的时区") from None
    return tz


def _is_valid_product_title_char(ch: str) -> bool:
    if ch == " ":
        return True
    code = ord(ch)
    if 0xFE00 <= code <= 0xFE0F or code == 0x20E3 or 0xE0100 <= code <= 0xE01EF:
        return False
    category = unicodedata.category(ch)
    return category.startswith(("L", "M")) or category == "Nd"


def valid_automatic_product_title(value: str) -> bool:
    if not value or not value.strip() or len(value) > 30:
        return False
    return all(_is_valid_product_title_char(ch) for ch in value)


def automatic_product_title(value: str) -> str:
    normalized = unicodedata.normalize("NFC", value or "")
    cleaned = "".join(ch if _is_valid_product_title_char(ch) else " " for ch in normalized)
    collapsed = re.sub(r" +", " ", cleaned).strip()
    return collapsed[:30].rstrip()


def parse_publication_plan(text: str) -> tuple[str, str]:
    """Extract (caption, product_title) from a series's 发布计划.md."""
    raw = (text or "").replace("\r\n", "\n").strip()
    if not raw:
        return "", ""
    sections: dict[str, list[str]] = {}
    current: str | None = None
    for line in raw.split("\n"):
        heading = re.match(r"^#{1,3}\s+(.+?)\s*$", line)
        if heading:
            current = heading.group(1).strip()
            sections.setdefault(current, [])
        elif current is not None:
            sections[current].append(line)
    if not sections:
        return raw, ""
    caption_keys = ("发布内容", "发布文案", "文案", "Caption", "caption")
    title_keys = ("购物车标题", "商品标题", "挂车标题", "Product Title")
    caption = ""
    for key in caption_keys:
        if key in sections:
            caption = "\n".join(sections[key]).strip()
            if caption:
                break
    product_title = ""
    for key in title_keys:
        if key in sections:
            candidate = "\n".join(sections[key]).strip()
            if candidate:
                product_title = automatic_product_title(candidate)
                break
    if not caption:
        caption = raw
    return caption, product_title


def _normalize_permissions(raw: Any) -> list[str]:
    if raw is None:
        return []
    if isinstance(raw, str):
        return [part.strip() for part in raw.replace(";", ",").split(",") if part.strip()]
    if isinstance(raw, list):
        out: list[str] = []
        for entry in raw:
            if isinstance(entry, str) and entry.strip():
                out.append(entry.strip())
            elif isinstance(entry, dict):
                for key in ("permission", "permissionCode", "permissionName", "code", "name", "value"):
                    val = entry.get(key)
                    if val is not None and str(val).strip():
                        out.append(str(val).strip())
                        break
        return out
    return []


def can_publish_shop_photo(account: dict[str, Any]) -> bool:
    if account.get("authSource") != "TIKTOK_SHOP_CREATOR":
        return False
    perms = set(account.get("permissions") or [])
    return (
        "PHOTO_SHOPPABLE_PERMISSION_PRODUCT" in perms
        or "PHOTO_SHOPPABLE_PERMISSION_SHOP" in perms
    )


def publishing_permissions(account: dict[str, Any]) -> list[str]:
    perms = set(account.get("permissions") or [])
    result: list[str] = []
    if account.get("authSource") == "TIKTOK_SHOP_CREATOR":
        live = "LIVE_STREAM_PERMISSION" in perms
        self_sale = "SELF_SALE_PERMISSION" in perms
        if can_publish_shop_photo(account):
            result.append("shopPhoto")
        if live and self_sale:
            result.append("shopVideo")
        if live:
            result.append("live")
        if self_sale:
            result.append("selfSale")
    else:
        if "video.publish" in perms:
            result.extend(["photo", "video"])
        if "comment.list" in perms:
            result.append("readComments")
        if "comment.list.manage" in perms:
            result.append("manageComments")
    return result


def public_photo_url(username: str, platform_post_id: str | None) -> str | None:
    handle = (username or "").lstrip("@")
    if (
        re.fullmatch(r"[\w.]{1,64}", handle)
        and isinstance(platform_post_id, str)
        and re.fullmatch(r"\d{8,30}", platform_post_id)
    ):
        return f"https://www.tiktok.com/@{handle}/photo/{platform_post_id}"
    return None


class LingtuCliBridge:
    """Invoke the local Lingtu CLI using its managed lingtuai credentials."""

    def _cli_path(self) -> str:
        state, cli = checked_cli()
        if state == "missing":
            raise PublishingError(503, "灵途 CLI 未安装，请先前往「授权信息」完成安装。")
        if state == "upgrade_required":
            raise PublishingError(503, "灵途 CLI 需要升级，请先前往「授权信息」完成升级。")
        if not cli:
            raise PublishingError(503, "灵途 CLI 暂不可用，请稍后重试。")
        return cli

    def _invoke(self, arguments: list[str], payload: dict[str, Any] | None = None, *, timeout: int = 30) -> Any:
        cli = self._cli_path()
        command = [
            cli,
            *arguments,
            "--system",
            "lingtuai",
            "--request-timeout",
            f"{timeout}s",
            "--json",
        ]
        try:
            result = subprocess.run(
                command,
                input=json.dumps(payload or {}, ensure_ascii=False),
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=timeout + 15,
            )
        except subprocess.TimeoutExpired:
            raise PublishingError(502, "连接灵途 AI 超时，请稍后重试。", uncertain=True) from None
        except OSError:
            raise PublishingError(503, "无法调用本机灵途 CLI，请稍后重试。") from None

        raw_output = result.stdout if result.returncode == 0 else (result.stderr or result.stdout)
        try:
            reply = json.loads(raw_output)
        except (ValueError, TypeError):
            raise PublishingError(502, "灵途 CLI 返回格式异常，请稍后重试。", uncertain=True) from None

        if not isinstance(reply, dict):
            raise PublishingError(502, "灵途 CLI 返回格式异常，请稍后重试。", uncertain=True)

        if result.returncode != 0 or reply.get("ok") is not True:
            error = reply.get("error") if isinstance(reply.get("error"), dict) else {}
            self._raise_cli_error(error)

        return reply.get("data")

    def _raise_cli_error(self, error: dict[str, Any]) -> None:
        err_type = str(error.get("type") or "").lower()
        status = error.get("status") or error.get("httpStatus")
        code = error.get("code")
        if (
            err_type in ("authentication", "authorization", "auth", "unauthenticated")
            or status in (401, 403)
            or code in (-2002, -2004, 401, 403)
        ):
            raise PublishingError(
                422,
                "本机尚未授权灵途 AI 或授权已失效，请先在 CLI 完成 lingtuai 授权。",
            )
        if status == 429 or code == 429 or err_type == "rate_limit":
            raise PublishingError(429, "请求灵途 AI 过于频繁，请稍后重试。")
        uncertain = (
            err_type in ("outcome_unknown", "timeout", "network")
            or (isinstance(status, int) and status >= 500)
        )
        message = error.get("message")
        if isinstance(message, str) and message.strip() and len(message.strip()) <= 200:
            raise PublishingError(502 if uncertain else 422, message.strip(), uncertain=uncertain)
        raise PublishingError(502, "灵途 AI 请求失败，请稍后重试。", uncertain=uncertain)

    def request(self, method: str, path: str, query: dict[str, Any] | None = None, body: dict[str, Any] | None = None, *, timeout: int = 30) -> Any:
        args = ["publish", "_request", "--method", method, "--path", path]
        if method != "GET":
            args.append("--confirm")
        payload = query if method == "GET" else body
        outer = self._invoke(args, payload, timeout=timeout)
        if not isinstance(outer, dict):
            raise PublishingError(502, "灵途 AI 返回数据异常，请稍后重试。", uncertain=True)
        if "code" in outer:
            code = outer.get("code")
            if code in (-2002, -2004, 401, 403):
                raise PublishingError(
                    422,
                    "本机尚未授权灵途 AI 或授权已失效，请先在 CLI 完成 lingtuai 授权。",
                )
            if code == 429:
                raise PublishingError(429, "请求灵途 AI 过于频繁，请稍后重试。")
            if code != 0:
                msg = outer.get("message")
                if isinstance(msg, str) and msg.strip():
                    raise PublishingError(422, msg.strip()[:200])
                raise PublishingError(502, "灵途 AI 接口返回错误，请稍后重试。")
            return outer.get("data")
        return outer

    def upload_file(self, file_path: Path) -> str:
        resolved = file_path.expanduser().resolve()
        data = self._invoke(
            ["publish", "_upload", "--file", str(resolved), "--confirm"],
            {},
            timeout=120,
        )
        if not isinstance(data, dict) or not data.get("file_id"):
            raise PublishingError(502, "图片上传未返回文件 ID，请稍后重试。", uncertain=True)
        return str(data["file_id"])

    def list_accounts(self) -> list[dict[str, Any]]:
        accounts: dict[str, dict[str, Any]] = {}
        page = 1
        while page <= 50:
            data = self.request(
                "GET",
                "/v1/creatorAccount/pageList",
                query={"pageSize": 100, "pageNumber": page, "valid": True},
            )
            if not isinstance(data, dict):
                raise PublishingError(502, "无法读取灵途 AI 授权帐号，请稍后重试。")
            items = data.get("list")
            if not isinstance(items, list):
                raise PublishingError(502, "无法读取灵途 AI 授权帐号，请稍后重试。")
            for item in items:
                if not isinstance(item, dict) or not item.get("valid"):
                    continue
                auth_source = item.get("authSource")
                creator_id = str(item.get("creatorId") or "").strip()
                if auth_source not in ALLOWED_AUTH_SOURCES or not creator_id:
                    continue
                raw_id = item.get("id")
                remote_account_id = "" if raw_id is None else str(raw_id).strip()
                username = str(item.get("username") or "").strip()[:255]
                perms = _normalize_permissions(
                    item.get("permissions")
                    if item.get("permissions") is not None
                    else item.get("permissionList")
                )
                accounts[f"{auth_source}:{creator_id}"] = {
                    "remoteAccountId": remote_account_id,
                    "creatorId": creator_id,
                    "username": username,
                    "authSource": auth_source,
                    "permissions": perms,
                }
            total_pages = data.get("totalPages")
            total = data.get("total", 0)
            page_size = data.get("pageSize", 100) or 100
            if not items:
                break
            if isinstance(total_pages, int) and page >= total_pages:
                break
            if total_pages is None and (len(items) < page_size or page * page_size >= int(total or 0)):
                break
            page += 1
        return list(accounts.values())

    def list_products(
        self,
        remote_account_id: str,
        creator_id: str,
        source: str,
        wanted: set[str] | None = None,
    ) -> list[dict[str, str]]:
        route = (
            "/v1/creator/tiktokshop/product/listByShop"
            if source == "SHOP"
            else "/v1/creator/tiktokshop/product/listByShowcase"
        )
        items: dict[str, dict[str, str]] = {}
        seen_tokens: set[str] = set()
        page_token: str | None = None
        for _ in range(20):
            query: dict[str, Any] = {
                "origin": "TIKTOK" if source == "SHOP" else "SHOWCASE",
                "pageSize": 20,
            }
            if remote_account_id and remote_account_id.isdigit():
                query["id"] = int(remote_account_id)
            else:
                query["creatorId"] = creator_id
            if page_token:
                query["pageToken"] = page_token
            data = self.request("GET", route, query=query)
            if not isinstance(data, dict):
                raise PublishingError(502, "暂时无法核对商品列表，请稍后重试。")
            products = data.get("products") or []
            for entry in products:
                if not isinstance(entry, dict):
                    continue
                pid = str(entry.get("id") or "").strip()
                title = str(entry.get("title") or "").strip()
                status = entry.get("status") if isinstance(entry.get("status"), dict) else {}
                if not pid or not title:
                    continue
                if status.get("isHidden") or status.get("inventoryStatus") == "OUT_OF_STOCK":
                    continue
                items[pid] = {"id": pid, "title": title, "source": source}
            next_token = data.get("nextPageToken")
            if not next_token or (wanted and wanted.issubset(items.keys())):
                break
            if next_token in seen_tokens:
                break
            seen_tokens.add(next_token)
            page_token = next_token
        return list(items.values())

    def search_music(
        self,
        remote_account_id: str,
        creator_id: str,
        keyword: str,
        page_token: str | None = None,
        search_id: str | None = None,
    ) -> dict[str, Any]:
        query: dict[str, Any] = {"keyword": keyword, "pageSize": 20}
        if remote_account_id and remote_account_id.isdigit():
            query["id"] = int(remote_account_id)
        else:
            query["creatorId"] = creator_id
        if page_token and search_id:
            query["pageToken"] = page_token
            query["searchId"] = search_id
        data = self.request("GET", "/v1/creator/tiktokshop/searchMusic", query=query)
        if not isinstance(data, dict):
            raise PublishingError(502, "暂时无法搜索音乐，请稍后重试。")
        tracks: list[dict[str, Any]] = []
        for entry in data.get("music") or []:
            if not isinstance(entry, dict):
                continue
            mid = str(entry.get("id") or "").strip()
            if not mid:
                continue
            play_url = entry.get("playUrl") if isinstance(entry.get("playUrl"), dict) else {}
            url_list = play_url.get("urlList") if isinstance(play_url.get("urlList"), list) else []
            preview_url = None
            for candidate in url_list:
                if isinstance(candidate, str):
                    parsed = urlparse(candidate)
                    if parsed.scheme == "https" and parsed.netloc:
                        preview_url = candidate
                        break
            tracks.append(
                {
                    "id": mid,
                    "title": str(entry.get("title") or "")[:500],
                    "author": str(entry.get("author") or "")[:500],
                    "duration": str(entry.get("duration") or "")[:32],
                    "previewUrl": preview_url,
                }
            )
        has_more = bool(data.get("hasMore"))
        next_token = data.get("nextPageToken")
        sid = data.get("searchId")
        return {
            "items": tracks,
            "nextPageToken": next_token if (has_more and sid and next_token) else None,
            "searchId": sid or None,
        }

    def create_post(self, payload: dict[str, Any]) -> dict[str, Any]:
        data = self.request("POST", "/v1/creator/post/create", body=payload, timeout=45)
        if not isinstance(data, dict) or not data.get("postId"):
            raise PublishingError(502, "发布接口未返回任务 ID。", uncertain=True)
        return data

    def post_detail(self, post_id: str) -> dict[str, Any]:
        data = self.request("GET", "/v1/creator/post/detail", query={"postId": post_id})
        if not isinstance(data, dict):
            raise PublishingError(502, "无法读取发布任务状态。", uncertain=True)
        return data

    def post_records(self, params: dict[str, Any]) -> list[dict[str, Any]]:
        query = {"pageNumber": 1, "pageSize": 50, **params}
        data = self.request("GET", "/v1/creator/post/pageList", query=query)
        if not isinstance(data, dict) or not isinstance(data.get("list"), list):
            raise PublishingError(502, "无法读取平台发布记录。", uncertain=True)
        return data["list"]


class AutoPublishingService:
    """Manage local publishing accounts, preview/submit workflows, and background polling."""

    def __init__(self, root: Path, bridge: LingtuCliBridge | None = None):
        self.root = root
        self.db_path = root / ".dashboard" / "auto-publishing.db"
        self.bridge = bridge or LingtuCliBridge()
        self._lock = Lock()
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.db_path, timeout=15)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        return conn

    def _init_db(self) -> None:
        with self._lock, closing(self._connect()) as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS publishing_accounts (
                    id TEXT PRIMARY KEY,
                    remote_account_id TEXT NOT NULL DEFAULT '',
                    creator_id TEXT NOT NULL,
                    username TEXT NOT NULL DEFAULT '',
                    auth_source TEXT NOT NULL,
                    time_zone TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    UNIQUE(auth_source, creator_id)
                );
                CREATE TABLE IF NOT EXISTS automatic_publications (
                    id TEXT PRIMARY KEY,
                    request_id TEXT NOT NULL,
                    request_hash TEXT NOT NULL,
                    series_id TEXT NOT NULL,
                    series_name TEXT NOT NULL DEFAULT '',
                    account_id TEXT NOT NULL,
                    creator_id TEXT NOT NULL,
                    username TEXT NOT NULL DEFAULT '',
                    time_zone TEXT NOT NULL,
                    caption TEXT NOT NULL,
                    product_id TEXT NOT NULL,
                    product_source TEXT NOT NULL,
                    product_title TEXT NOT NULL,
                    is_ai_generated INTEGER NOT NULL DEFAULT 1,
                    music_json TEXT,
                    image_paths_json TEXT NOT NULL,
                    status TEXT NOT NULL,
                    post_id TEXT,
                    platform_post_id TEXT,
                    work_url TEXT,
                    scheduled_at TEXT,
                    submitted_at TEXT,
                    published_at TEXT,
                    issue TEXT,
                    next_at REAL NOT NULL,
                    lease TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_auto_pub_request ON automatic_publications(request_id);
                CREATE INDEX IF NOT EXISTS idx_auto_pub_series ON automatic_publications(series_id, status);
                CREATE INDEX IF NOT EXISTS idx_auto_pub_queue ON automatic_publications(status, next_at);
                """
            )
            conn.commit()

    @staticmethod
    def _account_view(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": row["id"],
            "account": {
                "creatorId": row["creator_id"],
                "username": row["username"],
                "authSource": row["auth_source"],
            },
            "timeZone": row["time_zone"],
        }

    @staticmethod
    def _record_view(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": row["id"],
            "seriesId": row["series_id"],
            "seriesName": row["series_name"],
            "username": row["username"],
            "caption": row["caption"],
            "productTitle": row["product_title"],
            "status": row["status"],
            "timeZone": row["time_zone"],
            "scheduledAt": row["scheduled_at"],
            "publishedAt": row["published_at"],
            "createdAt": row["created_at"],
            "workUrl": row["work_url"],
            "issue": row["issue"],
        }

    def list_settings(self) -> dict[str, Any]:
        with self._lock, closing(self._connect()) as conn:
            rows = conn.execute(
                "SELECT * FROM publishing_accounts ORDER BY lower(username) ASC, id ASC"
            ).fetchall()
        return {"settings": [self._account_view(row) for row in rows]}

    def photo_permissions(self) -> dict[str, list[str]]:
        with self._lock, closing(self._connect()) as conn:
            rows = conn.execute(
                "SELECT id, creator_id, auth_source FROM publishing_accounts"
            ).fetchall()
        if not rows:
            return {"settingIds": []}
        try:
            remote = self.bridge.list_accounts()
        except PublishingError:
            return {"settingIds": []}
        photo_keys = {
            f"{item['authSource']}:{item['creatorId']}"
            for item in remote
            if any(p in ("shopPhoto", "photo") for p in publishing_permissions(item))
        }
        return {
            "settingIds": [
                row["id"]
                for row in rows
                if f"{row['auth_source']}:{row['creator_id']}" in photo_keys
            ]
        }

    def list_remote_accounts(self, *, shop_photo_only: bool = False) -> dict[str, Any]:
        accounts = self.bridge.list_accounts()
        if shop_photo_only:
            accounts = [item for item in accounts if can_publish_shop_photo(item)]
        return {
            "accounts": [
                {
                    "creatorId": item["creatorId"],
                    "username": item["username"],
                    "authSource": item["authSource"],
                    "permissions": publishing_permissions(item),
                }
                for item in accounts
            ]
        }

    def save_account(
        self,
        *,
        creator_id: str,
        auth_source: str,
        time_zone: str,
        account_id: str | None = None,
    ) -> dict[str, Any]:
        if auth_source not in ALLOWED_AUTH_SOURCES:
            raise PublishingError(422, "不支持的账号授权来源")
        tz = validate_time_zone(time_zone)
        accounts = self.bridge.list_accounts()
        matched = next(
            (
                item
                for item in accounts
                if item["creatorId"] == creator_id and item["authSource"] == auth_source
            ),
            None,
        )
        if not matched:
            raise PublishingError(422, "当前灵途 AI 授权下无法使用所选帐号，请重新选择。")

        now = _iso_utc(_utc_now())
        assert now is not None
        with self._lock, closing(self._connect()) as conn:
            if account_id:
                current = conn.execute(
                    "SELECT id FROM publishing_accounts WHERE id = ?",
                    (account_id,),
                ).fetchone()
                if not current:
                    raise PublishingError(404, "发布帐号不存在")
            existing = conn.execute(
                "SELECT id FROM publishing_accounts WHERE auth_source = ? AND creator_id = ?",
                (auth_source, creator_id),
            ).fetchone()
            if existing and existing["id"] != account_id:
                raise PublishingError(409, "这个帐号已添加到工作台。")

            if account_id:
                conn.execute(
                    """
                    UPDATE publishing_accounts
                    SET remote_account_id = ?, creator_id = ?, username = ?,
                        auth_source = ?, time_zone = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (
                        matched["remoteAccountId"],
                        matched["creatorId"],
                        matched["username"],
                        matched["authSource"],
                        tz,
                        now,
                        account_id,
                    ),
                )
                saved_id = account_id
            else:
                saved_id = uuid.uuid4().hex
                conn.execute(
                    """
                    INSERT INTO publishing_accounts (
                        id, remote_account_id, creator_id, username,
                        auth_source, time_zone, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        saved_id,
                        matched["remoteAccountId"],
                        matched["creatorId"],
                        matched["username"],
                        matched["authSource"],
                        tz,
                        now,
                        now,
                    ),
                )
            conn.commit()
            row = conn.execute(
                "SELECT * FROM publishing_accounts WHERE id = ?", (saved_id,)
            ).fetchone()
        return self._account_view(row)

    def delete_account(self, account_id: str) -> dict[str, bool]:
        with self._lock, closing(self._connect()) as conn:
            conn.execute("DELETE FROM publishing_accounts WHERE id = ?", (account_id,))
            conn.commit()
        return {"ok": True}

    def _require_shop_account(self, account_id: str) -> tuple[sqlite3.Row, dict[str, Any]]:
        with self._lock, closing(self._connect()) as conn:
            row = conn.execute(
                "SELECT * FROM publishing_accounts WHERE id = ? AND auth_source = 'TIKTOK_SHOP_CREATOR'",
                (account_id,),
            ).fetchone()
        if not row:
            raise PublishingError(422, "请选择已添加的 TikTok Shop 帐号。")
        remote_accounts = self.bridge.list_accounts()
        matched = next(
            (
                item
                for item in remote_accounts
                if item["creatorId"] == row["creator_id"] and can_publish_shop_photo(item)
            ),
            None,
        )
        if not matched:
            raise PublishingError(
                422,
                "帐号授权已失效或缺少带货图文权限，请重新授权或选择其他帐号。",
            )
        if matched["remoteAccountId"] and matched["remoteAccountId"] != row["remote_account_id"]:
            with self._lock, closing(self._connect()) as conn:
                conn.execute(
                    "UPDATE publishing_accounts SET remote_account_id = ?, username = ? WHERE id = ?",
                    (matched["remoteAccountId"], matched["username"], row["id"]),
                )
                conn.commit()
                row = conn.execute(
                    "SELECT * FROM publishing_accounts WHERE id = ?", (row["id"],)
                ).fetchone()
        return row, matched

    def search_music(
        self,
        account_id: str,
        keyword: str,
        page_token: str | None = None,
        search_id: str | None = None,
    ) -> dict[str, Any]:
        term = (keyword or "").strip()
        if not term or len(term) > 100:
            raise PublishingError(422, "请输入 1–100 字的音乐搜索关键词。")
        row, matched = self._require_shop_account(account_id)
        return self.bridge.search_music(
            matched["remoteAccountId"] or row["remote_account_id"],
            row["creator_id"],
            term,
            page_token=page_token,
            search_id=search_id,
        )

    def _inspect_series(self, index: Any, series_id: str) -> dict[str, Any]:
        snapshot = index.snapshot()
        series = next((item for item in snapshot.get("series", []) if item.get("id") == series_id), None)
        if not series or series.get("status") != "delivered":
            return {
                "seriesId": series_id,
                "title": "已交付图文",
                "product": "",
                "caption": "",
                "productTitle": "",
                "imageCount": 0,
                "images": [],
                "coverPage": None,
                "updatedAt": "",
                "issue": "成品已变更或未交付。",
            }

        pages = sorted(series.get("pages") or [], key=lambda p: p.get("number", 0))
        image_paths: list[Path] = []
        cover_page = None
        for page in pages:
            if not page.get("image"):
                continue
            path = index.image(series_id, page["number"])
            if path and path.is_file():
                if cover_page is None:
                    cover_page = page["number"]
                image_paths.append(path)

        caption = ""
        product_title = ""
        try:
            pub = index.publication_content(series_id)
            caption, product_title = parse_publication_plan(pub.get("text") or "")
        except (LookupError, UnicodeError, OSError):
            pass

        issue = None
        with self._lock, closing(self._connect()) as conn:
            reserved = conn.execute(
                f"SELECT id FROM automatic_publications WHERE series_id = ? AND status IN ({','.join('?' * len(RESERVED_STATUSES))}) LIMIT 1",
                (series_id, *RESERVED_STATUSES),
            ).fetchone()
        if reserved:
            issue = "这套图文已发布或正在自动发布。"
        elif not image_paths or len(image_paths) > MAX_IMAGES:
            issue = "带货图文需要 1–15 张图片。"
        else:
            for path in image_paths:
                try:
                    size = path.stat().st_size
                    if size < 1 or size > MAX_IMAGE_BYTES:
                        issue = "请使用 JPG、PNG 或 WebP 图片，单张最多 10 MB。"
                        break
                    with Image.open(path) as img:
                        if img.format not in ALLOWED_IMAGE_MIMES:
                            issue = "请使用 JPG、PNG 或 WebP 图片，单张最多 10 MB。"
                            break
                except (OSError, UnidentifiedImageError, ValueError):
                    issue = "部分图片无法读取，请检查成品目录。"
                    break

        return {
            "seriesId": series_id,
            "title": series.get("name") or series_id,
            "product": series.get("product") or "",
            "caption": caption,
            "productTitle": product_title,
            "imageCount": len(image_paths),
            "images": image_paths,
            "coverPage": cover_page,
            "updatedAt": series.get("updatedAt") or "",
            "issue": issue,
        }

    def preview(self, index: Any, series_ids: list[str]) -> dict[str, Any]:
        if not series_ids or len(series_ids) > 50:
            raise PublishingError(422, "一次最多选择 1–50 套成品。")
        items = []
        for sid in series_ids:
            info = self._inspect_series(index, sid)
            items.append(
                {
                    "seriesId": info["seriesId"],
                    "title": info["title"],
                    "product": info["product"],
                    "caption": info["caption"],
                    "productTitle": info["productTitle"],
                    "imageCount": info["imageCount"],
                    "coverPage": info["coverPage"],
                    "updatedAt": info["updatedAt"],
                    "issue": info["issue"],
                }
            )
        return {"items": items}

    def submit(self, index: Any, payload: dict[str, Any]) -> dict[str, Any]:
        request_id = str(payload.get("requestId") or "").strip()
        account_id = str(payload.get("accountId") or "").strip()
        tasks = payload.get("tasks") or []
        if not request_id or not account_id or not isinstance(tasks, list) or not (1 <= len(tasks) <= 50):
            raise PublishingError(422, "提交参数不完整。")

        request_hash = hashlib.sha256(
            json.dumps({"accountId": account_id, "tasks": tasks}, sort_keys=True, ensure_ascii=False).encode("utf-8")
        ).hexdigest()

        with self._lock, closing(self._connect()) as conn:
            prior = conn.execute(
                "SELECT * FROM automatic_publications WHERE request_id = ? ORDER BY id ASC",
                (request_id,),
            ).fetchall()
        if prior:
            if any(row["request_hash"] != request_hash for row in prior):
                raise PublishingError(409, "本次提交内容已变更，请重新打开发布页面。")
            return {"items": [self._record_view(row) for row in prior]}

        seen_series: set[str] = set()
        now = _utc_now()
        max_time = now.timestamp() + SCHEDULE_WINDOW_SECONDS
        for idx, task in enumerate(tasks, start=1):
            sid = str(task.get("seriesId") or "").strip()
            if not sid or sid in seen_series:
                raise PublishingError(422, "同一套图文只能选择一次。")
            seen_series.add(sid)
            caption = str(task.get("caption") or "").strip()
            if not caption or len(caption) > 4000:
                raise PublishingError(422, f"第 {idx} 条请输入 1–4000 个字符的发布文案。")
            product_id = str(task.get("productId") or "").strip()
            if not product_id or len(product_id) > 128:
                raise PublishingError(422, f"第 {idx} 条请输入商品 PID。")
            product_title = str(task.get("productTitle") or "").strip()
            if product_title and not valid_automatic_product_title(product_title):
                raise PublishingError(422, f"第 {idx} 条的购物车标题须为 1–30 个文字、数字或空格。")
            scheduled_raw = task.get("scheduledAt")
            if scheduled_raw is not None:
                dt = _parse_iso(str(scheduled_raw))
                if dt is None or dt.timestamp() <= now.timestamp() or dt.timestamp() > max_time:
                    raise PublishingError(422, f"第 {idx} 条请选择未来 30 天内的发布时间。")

        account_row, remote_account = self._require_shop_account(account_id)
        wanted = {str(task["productId"]).strip() for task in tasks}
        remote_id = remote_account["remoteAccountId"] or account_row["remote_account_id"]

        products_by_id: dict[str, dict[str, str]] = {}
        lookup_failed = False
        for source in ("SHOP", "SHOWCASE"):
            try:
                found = self.bridge.list_products(remote_id, account_row["creator_id"], source, wanted)
                for item in found:
                    products_by_id.setdefault(item["id"], item)
            except PublishingError:
                lookup_failed = True

        records_to_insert: list[tuple[Any, ...]] = []
        created_iso = _iso_utc(_utc_now())
        now_ts = time.time()
        for idx, task in enumerate(tasks, start=1):
            sid = str(task["seriesId"]).strip()
            info = self._inspect_series(index, sid)
            if info["issue"]:
                raise PublishingError(409, f"第 {idx} 条：{info['issue']}")
            pid = str(task["productId"]).strip()
            product = products_by_id.get(pid)
            if not product:
                if lookup_failed:
                    raise PublishingError(502, "暂时无法核对所选商品，请稍后重试。")
                raise PublishingError(422, f"第 {idx} 条商品无法通过所选帐号挂载，请更换商品或帐号。")
            product_title = str(task.get("productTitle") or "").strip() or automatic_product_title(product["title"])
            if not valid_automatic_product_title(product_title):
                raise PublishingError(422, f"请为第 {idx} 条填写购物车标题，须为 1–30 个文字、数字或空格。")
            music = task.get("music")
            music_json = None
            if isinstance(music, dict) and str(music.get("id") or "").strip():
                music_json = json.dumps(
                    {
                        "id": str(music["id"]).strip()[:128],
                        "title": str(music.get("title") or "")[:500],
                        "author": str(music.get("author") or "")[:500],
                        "duration": str(music.get("duration") or "")[:32],
                    },
                    ensure_ascii=False,
                )
            scheduled_dt = _parse_iso(task.get("scheduledAt")) if task.get("scheduledAt") else None
            records_to_insert.append(
                (
                    uuid.uuid4().hex,
                    request_id,
                    request_hash,
                    sid,
                    info["title"],
                    account_row["id"],
                    account_row["creator_id"],
                    account_row["username"],
                    account_row["time_zone"],
                    str(task["caption"]).strip(),
                    pid,
                    product["source"],
                    product_title,
                    1 if task.get("isAiGenerated", True) else 0,
                    music_json,
                    json.dumps([str(p) for p in info["images"]], ensure_ascii=False),
                    "queued",
                    None,
                    None,
                    None,
                    _iso_utc(scheduled_dt),
                    None,
                    None,
                    None,
                    now_ts,
                    None,
                    created_iso,
                    created_iso,
                )
            )

        with self._lock, closing(self._connect()) as conn:
            prior = conn.execute(
                "SELECT * FROM automatic_publications WHERE request_id = ? ORDER BY id ASC",
                (request_id,),
            ).fetchall()
            if prior:
                return {"items": [self._record_view(row) for row in prior]}
            conn.executemany(
                """
                INSERT INTO automatic_publications (
                    id, request_id, request_hash, series_id, series_name,
                    account_id, creator_id, username, time_zone, caption,
                    product_id, product_source, product_title, is_ai_generated,
                    music_json, image_paths_json, status, post_id,
                    platform_post_id, work_url, scheduled_at, submitted_at,
                    published_at, issue, next_at, lease, created_at, updated_at
                ) VALUES (
                    ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?
                )
                """,
                records_to_insert,
            )
            conn.commit()
            rows = conn.execute(
                "SELECT * FROM automatic_publications WHERE request_id = ? ORDER BY id ASC",
                (request_id,),
            ).fetchall()
        return {"items": [self._record_view(row) for row in rows]}

    def list_records(self, page: int = 1, page_size: int = 20) -> dict[str, Any]:
        page = max(1, page)
        page_size = max(1, min(100, page_size))
        with self._lock, closing(self._connect()) as conn:
            total = conn.execute("SELECT COUNT(*) FROM automatic_publications").fetchone()[0]
            current_page = min(page, max(1, (total + page_size - 1) // page_size))
            rows = conn.execute(
                """
                SELECT * FROM automatic_publications
                ORDER BY created_at DESC, id DESC
                LIMIT ? OFFSET ?
                """,
                (page_size, (current_page - 1) * page_size),
            ).fetchall()
        return {
            "items": [self._record_view(row) for row in rows],
            "total": total,
            "page": current_page,
            "pageSize": page_size,
        }

    def reconcile(self, record_id: str) -> dict[str, Any]:
        with self._lock, closing(self._connect()) as conn:
            job = conn.execute(
                "SELECT * FROM automatic_publications WHERE id = ?", (record_id,)
            ).fetchone()
        if not job:
            raise PublishingError(404, "发布记录不存在")
        if job["status"] != "unknown" or job["post_id"] or not job["submitted_at"]:
            return self._record_view(job)

        target_dt = _parse_iso(job["scheduled_at"] or job["submitted_at"])
        if target_dt is None:
            raise PublishingError(409, "缺少提交时间，无法自动核对。")
        scheduled_ms = int(target_dt.timestamp() * 1000)

        results = self.bridge.post_records(
            {
                "creatorUsername": job["username"].lstrip("@"),
                "platform": "TIKTOK_SHOP",
                "beginTime": str(scheduled_ms),
                "endTime": str(scheduled_ms),
            }
        )
        image_names = [Path(p).name for p in json.loads(job["image_paths_json"])]
        matches = []
        for row in results:
            if row.get("platform") != "TIKTOK_SHOP":
                continue
            if row.get("title") != job["caption"]:
                continue
            if str(row.get("creatorUsername") or "").lstrip("@").lower() != job["username"].lstrip("@").lower():
                continue
            remote_dt = _publication_time(row.get("scheduledAt"))
            if remote_dt is None or int(remote_dt.timestamp() * 1000) != scheduled_ms:
                continue
            links = row.get("productLinks") or []
            if len(links) != 1:
                continue
            link = links[0]
            if (
                str(link.get("productId") or "") != job["product_id"]
                or str(link.get("title") or "") != job["product_title"]
                or str(link.get("source") or "") != job["product_source"]
            ):
                continue
            source_files = (row.get("snapshot") or {}).get("sourceFiles") or []
            if len(source_files) != len(image_names):
                continue
            if not all(
                f.get("materialType") == "PHOTO" and f.get("name") == name
                for f, name in zip(source_files, image_names)
            ):
                continue
            matches.append(row)

        if len(matches) != 1 or not matches[0].get("postId"):
            raise PublishingError(409, "暂未找到唯一匹配的发布任务，请稍后再次核对。")

        matched_post_id = str(matches[0]["postId"])
        now_iso = _iso_utc(_utc_now())
        with self._lock, closing(self._connect()) as conn:
            claimed = conn.execute(
                "SELECT id FROM automatic_publications WHERE id != ? AND post_id = ?",
                (record_id, matched_post_id),
            ).fetchone()
            if claimed:
                raise PublishingError(409, "匹配到的发布任务已登记，请核对发布记录。")
            conn.execute(
                """
                UPDATE automatic_publications
                SET post_id = ?, status = 'scheduled', issue = NULL,
                    next_at = ?, lease = NULL, updated_at = ?
                WHERE id = ? AND status = 'unknown' AND post_id IS NULL
                """,
                (matched_post_id, time.time(), now_iso, record_id),
            )
            conn.commit()
            updated = conn.execute(
                "SELECT * FROM automatic_publications WHERE id = ?", (record_id,)
            ).fetchone()
        return self._record_view(updated)

    def _save_job(self, job_id: str, current_lease: str, **fields: Any) -> bool:
        fields["updated_at"] = _iso_utc(_utc_now())
        assignments = ", ".join(f"{key} = ?" for key in fields)
        values = [*fields.values(), job_id, current_lease]
        with self._lock, closing(self._connect()) as conn:
            cursor = conn.execute(
                f"UPDATE automatic_publications SET {assignments} WHERE id = ? AND lease = ?",
                values,
            )
            conn.commit()
            return cursor.rowcount > 0

    def process_one(self, job: sqlite3.Row) -> None:
        lease = uuid.uuid4().hex
        now_ts = time.time()
        next_status = "uploading" if job["status"] == "queued" else job["status"]
        with self._lock, closing(self._connect()) as conn:
            cursor = conn.execute(
                """
                UPDATE automatic_publications
                SET next_at = ?, lease = ?, status = ?, updated_at = ?
                WHERE id = ? AND status = ? AND next_at = ? AND (lease IS ? OR lease = ?)
                """,
                (
                    now_ts + 15 * 60,
                    lease,
                    next_status,
                    _iso_utc(_utc_now()),
                    job["id"],
                    job["status"],
                    job["next_at"],
                    job["lease"],
                    job["lease"],
                ),
            )
            conn.commit()
            if cursor.rowcount == 0:
                return

        post_id = job["post_id"]
        starting_remote = False
        try:
            if not post_id:
                if job["status"] == "submitting":
                    self._save_job(
                        job["id"],
                        lease,
                        status="unknown",
                        lease=None,
                        issue="提交结果待核对，请先核实平台发布记录。",
                    )
                    return

                image_paths = [Path(p) for p in json.loads(job["image_paths_json"])]
                if not image_paths or len(image_paths) > MAX_IMAGES:
                    raise PublishingError(422, "图片数量不符合要求。")
                business_ids: list[str] = []
                for path in image_paths:
                    if not path.is_file():
                        raise PublishingError(422, "成品图片已不存在，请检查目录。")
                    business_ids.append(self.bridge.upload_file(path))

                scheduled_dt = _parse_iso(job["scheduled_at"]) if job["scheduled_at"] else None
                if scheduled_dt and scheduled_dt <= _utc_now():
                    self._save_job(
                        job["id"],
                        lease,
                        status="failed",
                        lease=None,
                        issue="素材准备时已超过排期，请重新选择发布时间。",
                    )
                    return

                submitted_dt = _utc_now()
                if not self._save_job(
                    job["id"],
                    lease,
                    status="submitting",
                    submitted_at=_iso_utc(submitted_dt),
                    next_at=time.time() + 120,
                ):
                    return

                starting_remote = True
                music = json.loads(job["music_json"]) if job["music_json"] else None
                photo_payload: dict[str, Any] = {
                    "postType": "MULTI_PHOTO_ONE_ANCHOR",
                    "businessIds": business_ids,
                    "isAiGenerated": bool(job["is_ai_generated"]),
                    "productLinks": [
                        {
                            "productId": job["product_id"],
                            "title": job["product_title"],
                            "source": job["product_source"],
                        }
                    ],
                }
                if music:
                    photo_payload["musicInfo"] = music

                created = self.bridge.create_post(
                    {
                        "businessId": business_ids[0],
                        "businessType": "FILE",
                        "creatorId": job["creator_id"],
                        "title": job["caption"],
                        "platform": "TIKTOK_SHOP",
                        "mediaType": "PHOTO",
                        "scheduledAt": int((scheduled_dt or submitted_dt).timestamp() * 1000),
                        "scheduledTz": job["time_zone"],
                        "tiktokShopPhoto": photo_payload,
                    }
                )
                post_id = str(created["postId"])
                self._save_job(
                    job["id"],
                    lease,
                    post_id=post_id,
                    status="scheduled",
                    lease=None,
                    issue=None,
                    next_at=time.time(),
                )
                return

            detail = self.bridge.post_detail(post_id)
            result = detail
            status = str(detail.get("status") or "")
            if status in ("SUCCESS", "COMPLETED") and not detail.get("platformPostId"):
                try:
                    records = self.bridge.post_records({"postId": post_id})
                    matched = next(
                        (r for r in records if str(r.get("postId")) == post_id and r.get("platformPostId")),
                        None,
                    )
                    if matched:
                        result = matched
                except PublishingError:
                    pass

            status = str(result.get("status") or "")
            if status in ("SUCCESS", "COMPLETED"):
                platform_post_id = str(result.get("platformPostId") or "") or None
                published_dt = _publication_time(result.get("publishedAt"))
                self._save_job(
                    job["id"],
                    lease,
                    status="published",
                    platform_post_id=platform_post_id,
                    work_url=public_photo_url(job["username"], platform_post_id),
                    published_at=_iso_utc(published_dt),
                    issue=None,
                    lease=None,
                )
            elif status in ("FAILED", "SUBMIT_FAILED", "PRE_CHECK_REJECTED", "CANCELLED"):
                cancelled = status == "CANCELLED"
                reason = result.get("reason")
                default_issue = "平台未能发布。请检查帐号授权、商品及素材后重试。"
                self._save_job(
                    job["id"],
                    lease,
                    status="cancelled" if cancelled else "failed",
                    lease=None,
                    issue=None if cancelled else (str(reason).strip()[:200] if reason else default_issue),
                )
            else:
                is_scheduled = status in ("WAITING_SUBMIT", "SCHEDULED")
                scheduled_dt = _parse_iso(job["scheduled_at"]) if job["scheduled_at"] else None
                delay = 60 if (is_scheduled and scheduled_dt and scheduled_dt.timestamp() > time.time() + 60) else 15
                self._save_job(
                    job["id"],
                    lease,
                    status="scheduled" if is_scheduled else "processing",
                    lease=None,
                    issue="平台处理超时，仍在核对发布结果。" if status == "PROCESSING_TIMEOUT" else None,
                    next_at=time.time() + delay,
                )
        except Exception as exc:
            if post_id:
                self._save_job(
                    job["id"],
                    lease,
                    post_id=post_id,
                    status="processing" if job["status"] == "processing" else "scheduled",
                    issue="暂时无法更新发布状态，系统会继续查询。",
                    lease=None,
                    next_at=time.time() + 60,
                )
            else:
                uncertain = starting_remote and (not isinstance(exc, PublishingError) or exc.uncertain)
                issue = (
                    "提交结果待核对，请先核实平台发布记录。"
                    if uncertain
                    else (
                        exc.message
                        if isinstance(exc, PublishingError) and exc.message
                        else (
                            "发布请求未被接受，请检查排期、帐号、商品和素材。"
                            if starting_remote
                            else "暂时无法准备素材，请检查帐号与图片后重试。"
                        )
                    )
                )
                self._save_job(
                    job["id"],
                    lease,
                    status="unknown" if uncertain else "failed",
                    lease=None,
                    issue=issue,
                )

    def tick(self) -> int:
        now_ts = time.time()
        with self._lock, closing(self._connect()) as conn:
            jobs = conn.execute(
                f"""
                SELECT * FROM automatic_publications
                WHERE status IN ({','.join('?' * len(ACTIVE_STATUSES))})
                  AND next_at <= ?
                ORDER BY next_at ASC, id ASC
                LIMIT 3
                """,
                (*ACTIVE_STATUSES, now_ts),
            ).fetchall()
        for job in jobs:
            self.process_one(job)
        return len(jobs)
