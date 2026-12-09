"""Serve the local board, indexed files and bounded-size image previews."""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import logging
import os
import socket
import sqlite3
import subprocess
import sys
import tempfile
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from threading import Lock
from typing import Annotated, Literal, Optional
from urllib.error import URLError
from urllib.request import ProxyHandler, build_opener

import uvicorn
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from PIL import Image, ImageOps, UnidentifiedImageError
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from cli_status import read_cli_status
from indexer import Index, ReviewConflict
from product_library import IMAGE_MEDIA_TYPES, find_image, read_products, trash_asset


ROOT = Path(os.environ.get("LINGTU_BOARD_ROOT") or Path(__file__).resolve().parents[1]).resolve()
DIST = Path(os.environ.get("LINGTU_BOARD_DIST") or ROOT / "dashboard" / "web" / "dist").resolve()
PROJECT_KEY = hashlib.sha256(os.fsencode(ROOT)).hexdigest()[:20]
DEFAULT_PORT = 47321
IMAGE_TYPES = {"JPEG": "image/jpeg", "PNG": "image/png", "WEBP": "image/webp"}


class SeriesReview(BaseModel):
    action: Literal["deliver", "revise", "discard"]
    token: str = Field(pattern=r"^[0-9a-f]{32}$")
    page: Optional[int] = Field(default=None, ge=1, le=50, strict=True)
    note: str = Field(default="", max_length=2000)


class PublicationEdit(BaseModel):
    version: str = Field(pattern=r"^[0-9a-f]{64}$")
    text: str = Field(max_length=100000)


class ProgressRemoval(BaseModel):
    status: Literal["planning", "generating", "compose", "review", "rework", "delivered"]
    updatedAt: str = Field(max_length=40)


class ProductTrash(BaseModel):
    product: str = Field(min_length=1, max_length=255)
    asset: str = Field(min_length=1, max_length=255)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


def render_thumbnail(source: Path, cache: Path) -> Path:
    stat = source.stat()
    # A replacement at the same path must get a fresh preview after a rework.
    key = hashlib.sha256(os.fsencode(source) + f"|{stat.st_mtime_ns}|{stat.st_size}".encode()).hexdigest()
    target = cache / (key + ".webp")
    if target.is_file():
        return target
    cache.mkdir(parents=True, exist_ok=True)
    with Image.open(source) as original:
        original.draft("RGB", (540, 720))
        picture = ImageOps.exif_transpose(original)
        picture.thumbnail((540, 720), Image.Resampling.LANCZOS)
        with tempfile.NamedTemporaryFile(dir=cache, delete=False) as temporary:
            name = temporary.name
        try:
            picture.convert("RGB").save(name, format="WEBP", quality=82)
            os.replace(name, target)
        finally:
            Path(name).unlink(missing_ok=True)
    return target


def trash_paths(paths: list[Path]) -> None:
    if sys.platform != "darwin":
        raise OSError("当前系统未配置废纸篓")
    script = """
    ObjC.import('Foundation');
    function run(argv) {
        let failed = false;
        for (const path of argv) {
            const url = $.NSURL.fileURLWithPath(path);
            const error = Ref();
            if (!$.NSFileManager.defaultManager.trashItemAtURLResultingItemURLError(url, null, error)) {
                failed = true;
            }
        }
        if (failed) throw Error('无法移到废纸篓');
    }
    """
    try:
        subprocess.run(["/usr/bin/osascript", "-l", "JavaScript", "-e", script, *map(str, paths)],
                       check=True, capture_output=True, timeout=30)
    except subprocess.SubprocessError as error:
        raise OSError("无法移到废纸篓") from error


def move_to_trash(folder: Path) -> None:
    trash_paths([folder])


def copy_folder_paths(paths: list[Path]) -> None:
    script = r"""
    ObjC.import('AppKit');
    function run(paths) {
        const clipboard = $.NSPasteboard.generalPasteboard;
        clipboard.clearContents;
        if (!clipboard.setStringForType(paths.join('\n'), $.NSPasteboardTypeString)) {
            throw Error('无法写入剪贴板');
        }
    }
    """
    subprocess.run(["/usr/bin/osascript", "-l", "JavaScript", "-e", script, *map(str, paths)],
                   check=True, capture_output=True, timeout=10)


def create_app(root: Path, dist: Path, open_url: str | None = None, *, api_only: bool = False) -> FastAPI:
    index = Index(root)
    cache = root / ".dashboard" / "thumbs"
    product_writer = Lock()
    log = logging.getLogger("uvicorn.error")

    async def refresh():
        while True:
            await asyncio.sleep(3)
            try:
                await asyncio.to_thread(index.sync)
            except Exception:
                log.exception("看板本轮同步失败，将在下次同步时重试")

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        await asyncio.to_thread(index.sync)
        worker = asyncio.create_task(refresh())
        if open_url:
            # Uvicorn starts accepting connections immediately after startup.
            asyncio.get_running_loop().call_later(0.3, open_browser, open_url)
        try:
            yield
        finally:
            worker.cancel()
            with suppress(asyncio.CancelledError):
                await worker

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])

    @app.get("/api/health")
    def health():
        return {"app": "lingtu-local-board", "project": PROJECT_KEY}

    @app.get("/api/board")
    def board():
        return index.snapshot()

    @app.get("/api/local-products")
    def local_products():
        try:
            products = sorted(
                folder.name for folder in (root / "产品素材").iterdir()
                if not folder.name.startswith(".") and not folder.is_symlink() and folder.is_dir()
            )
        except FileNotFoundError:
            products = []
        except OSError:
            raise HTTPException(503, "暂时无法读取本地产品素材") from None
        return {"products": products}

    @app.get("/api/product-library")
    def product_library():
        try:
            return JSONResponse({"products": read_products(root)}, headers={"Cache-Control": "no-store"})
        except OSError:
            raise HTTPException(503, "暂时无法读取本地产品素材") from None

    @app.get("/api/product-library/image")
    def product_image(product: str, asset: str, source: Optional[int] = None, thumb: bool = False):
        try:
            path = find_image(root, product, asset, source)
            if path is None:
                raise HTTPException(404, "素材图片暂时无法找到")
            media_type = IMAGE_MEDIA_TYPES[path.suffix.lower()]
            if thumb:
                path, media_type = render_thumbnail(path, cache), "image/webp"
        except (OSError, RuntimeError, ValueError, Image.DecompressionBombError):
            raise HTTPException(422, "素材图片暂时无法读取") from None
        return FileResponse(path, media_type=media_type, headers={
            "Cache-Control": "private, no-cache", "X-Content-Type-Options": "nosniff",
        })

    @app.post("/api/product-library/trash")
    def trash_product_image(entry: ProductTrash, request: Request):
        if request.headers.get("origin") != str(request.base_url).rstrip("/"):
            raise HTTPException(403, "请从本机产品库移除图片")
        try:
            with product_writer:
                trash_asset(root, entry.product, entry.asset, entry.sha256, move_to_trash)
        except LookupError as error:
            raise HTTPException(404, str(error)) from None
        except ValueError as error:
            raise HTTPException(409, str(error)) from None
        except (OSError, RuntimeError, subprocess.SubprocessError):
            log.exception("产品图片移到废纸篓失败")
            raise HTTPException(503, "暂时无法将图片移到废纸篓，请重试") from None
        return {"ok": True}

    @app.get("/api/cli-status")
    def cli_status():
        return JSONResponse(read_cli_status(), headers={"Cache-Control": "no-store"})

    @app.post("/api/series/{series_id}/review")
    def review_series(series_id: str, review: SeriesReview, request: Request):
        if request.headers.get("origin") != str(request.base_url).rstrip("/"):
            raise HTTPException(403, "请在本机工作台确认图文")
        try:
            return index.review_series(series_id, review.token, review.action, review.page, review.note)
        except LookupError as error:
            if type(error) is LookupError:
                raise HTTPException(404, str(error)) from None
            log.exception("图文确认读取失败")
            raise HTTPException(409, "无法读取完整的任务档案，请刷新后重试") from None
        except ReviewConflict as error:
            raise HTTPException(409, str(error)) from None
        except (OSError, ValueError, TypeError, sqlite3.Error):
            log.exception("图文确认失败")
            raise HTTPException(409, "暂时无法完成操作，请刷新后核对图片和发布计划") from None

    @app.post("/api/series/{series_id}/trash")
    def trash_series(series_id: str, request: Request, updated_at: str = Query(..., max_length=40)):
        if request.headers.get("origin") != str(request.base_url).rstrip("/"):
            raise HTTPException(403, "请从本机成品库移除图文")
        try:
            return index.trash_delivery(series_id, updated_at, move_to_trash)
        except LookupError as error:
            raise HTTPException(404, str(error)) from None
        except ValueError as error:
            raise HTTPException(409, str(error)) from None
        except (OSError, sqlite3.Error):
            log.exception("成品移到废纸篓失败")
            raise HTTPException(503, "暂时无法移到废纸篓，请刷新后重试") from None

    @app.post("/api/series/trash")
    def trash_batch(entries: dict[str, str], request: Request):
        if request.headers.get("origin") != str(request.base_url).rstrip("/"):
            raise HTTPException(403, "请从本机成品库移除图文")
        try:
            return index.trash_deliveries(entries, move_to_trash)
        except (OSError, sqlite3.Error):
            log.exception("批量移到废纸篓失败")
            raise HTTPException(503, "批量移除中断，请刷新后查看结果") from None

    @app.post("/api/series/copy")
    def copy_batch(ids: Annotated[list[str], Field(min_length=1)], request: Request):
        if request.headers.get("origin") != str(request.base_url).rstrip("/"):
            raise HTTPException(403, "请从本机成品库复制图文")
        if sys.platform != "darwin":
            raise HTTPException(501, "批量复制目前仅支持 macOS")
        try:
            folders = index.delivery_folders(ids)
            copy_folder_paths(folders)
        except LookupError as error:
            raise HTTPException(409, str(error)) from None
        except (OSError, sqlite3.Error, subprocess.SubprocessError):
            raise HTTPException(503, "暂时无法复制成品，请重试") from None
        return {"count": len(folders)}

    @app.post("/api/progress/remove")
    def remove_progress(entries: dict[str, ProgressRemoval], request: Request):
        if request.headers.get("origin") != str(request.base_url).rstrip("/"):
            raise HTTPException(403, "请从本机生成进度移除图文")
        try:
            return index.remove_progress({key: (item.status, item.updatedAt) for key, item in entries.items()})
        except (OSError, ValueError, sqlite3.Error):
            log.exception("生成进度移除中断")
            raise HTTPException(503, "移除中断，请刷新后查看结果") from None

    @app.get("/api/series/{series_id}/pages/{number}/image")
    def image(series_id: str, number: int, thumb: bool = False):
        source = index.image(series_id, number)
        if not source or not source.is_file():
            raise HTTPException(404, "本页图片尚未就绪")
        try:
            if thumb:
                path, media_type = render_thumbnail(source, cache), "image/webp"
            else:
                with Image.open(source) as original:
                    media_type = IMAGE_TYPES.get(original.format or "")
                if not media_type:
                    raise HTTPException(415, "图片格式无法预览")
                path = source
        except (OSError, UnidentifiedImageError, Image.DecompressionBombError, ValueError):
            raise HTTPException(422, "图片暂时无法读取")
        return FileResponse(path, media_type=media_type, headers={"Cache-Control": "private, no-cache"})

    @app.get("/api/series/{series_id}/publication")
    def publication(series_id: str):
        try:
            return JSONResponse(index.publication_content(series_id), headers={"Cache-Control": "no-store"})
        except LookupError:
            raise HTTPException(404, "发布计划尚未就绪")
        except (UnicodeError, OSError):
            raise HTTPException(404, "发布计划暂时无法读取")

    @app.put("/api/series/{series_id}/publication")
    def save_publication(series_id: str, edit: PublicationEdit, request: Request):
        if request.headers.get("origin") != str(request.base_url).rstrip("/"):
            raise HTTPException(403, "请在本机工作台编辑发布计划")
        try:
            return index.save_publication(series_id, edit.version, edit.text)
        except LookupError as error:
            raise HTTPException(404, str(error)) from None
        except ReviewConflict as error:
            raise HTTPException(409, str(error)) from None
        except (OSError, ValueError, sqlite3.Error):
            log.exception("发布计划保存失败")
            raise HTTPException(409, "暂时无法保存发布计划，请重试") from None

    @app.post("/api/series/{series_id}/open")
    def open_folder(series_id: str, request: Request):
        if request.headers.get("origin") != str(request.base_url).rstrip("/"):
            raise HTTPException(403, "请从本机看板打开目录")
        folder = index.folder(series_id)
        if not folder or not folder.is_dir():
            raise HTTPException(404, "交付目录尚未就绪")
        try:
            if os.name == "nt":
                os.startfile(str(folder))
            else:
                command = "/usr/bin/open" if sys.platform == "darwin" else "xdg-open"
                subprocess.run([command, str(folder)], check=True, timeout=5)
        except (OSError, subprocess.SubprocessError):
            raise HTTPException(503, "文件管理器暂时无法打开目录")
        return {"ok": True}

    if not api_only:
        app.mount("/", StaticFiles(directory=dist, html=True), name="web")
    return app


def already_running(url: str) -> bool:
    try:
        opener = build_opener(ProxyHandler({}))
        with opener.open(url + "/api/health", timeout=0.4) as response:
            data = json.loads(response.read(2048))
        return data == {"app": "lingtu-local-board", "project": PROJECT_KEY}
    except (OSError, URLError, ValueError):
        return False


def open_browser(url: str):
    if os.name == "nt":
        os.startfile(url)
    else:
        command = "/usr/bin/open" if sys.platform == "darwin" else "xdg-open"
        subprocess.Popen([command, url])


def main():
    parser = argparse.ArgumentParser(description="启动本机图文看板")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--api-only", action="store_true", help="仅提供数据接口，并向启动器输出实际地址")
    browser = parser.add_mutually_exclusive_group()
    browser.add_argument("--open", dest="open_page", action="store_true", help="启动后打开默认浏览器")
    browser.add_argument("--no-open", dest="open_page", action="store_false", help="仅提供本地网页")
    parser.set_defaults(open_page=False)
    args = parser.parse_args()
    if not 0 <= args.port <= 65535:
        parser.error("请选择有效端口")

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        option = socket.SO_EXCLUSIVEADDRUSE if os.name == "nt" else socket.SO_REUSEADDR
        listener.setsockopt(socket.SOL_SOCKET, option, 1)
        try:
            listener.bind(("127.0.0.1", args.port))
            listener.listen(128)
        except OSError:
            url = f"http://127.0.0.1:{args.port}"
            if not args.api_only and already_running(url):
                print(f"看板已启动  {url}", flush=True)
                if args.open_page:
                    open_browser(url)
                return
            raise SystemExit(f"无法监听 {url}，请检查端口占用。") from None

        url = f"http://127.0.0.1:{listener.getsockname()[1]}"
        app = create_app(ROOT, DIST, url if args.open_page and not args.api_only else None, api_only=args.api_only)
        if args.api_only:
            print(json.dumps({"apiUrl": url}, separators=(",", ":")), flush=True)
        else:
            print(f"图文看板  {url}", flush=True)
        server = uvicorn.Server(uvicorn.Config(app, access_log=False, proxy_headers=False))
        server.run(sockets=[listener])
        if not server.started:
            raise SystemExit("本地看板启动失败")


if __name__ == "__main__":
    main()
