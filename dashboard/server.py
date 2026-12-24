"""Serve the local board, indexed files and bounded-size image previews."""

from __future__ import annotations

import argparse
import asyncio
import base64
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
from typing import Annotated, Literal, Optional, Union
from urllib.error import URLError
from urllib.request import ProxyHandler, build_opener

import uvicorn
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from PIL import Image, ImageOps, UnidentifiedImageError
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool
from starlette.middleware.trustedhost import TrustedHostMiddleware

from auto_publishing import AutoPublishingService, PublishingError
from cli_status import read_cli_authorizations, read_cli_status, read_creator_hall
import creator_tasks
import cover_planning
from release_update import create_update_check
import remake_previews
from track import normalize_draft, register_remake
from image_models import ImageModelCatalog, PriceTier, model_settings, save_model, selected_spec
from indexer import Index, ReviewConflict
import product_models
import storyboard
import storyboard_library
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


class DeliveryLabelEdit(BaseModel):
    label: str = Field(max_length=24, pattern=r"^[^\x00-\x1f\x7f]*$")


class ProgressRemoval(BaseModel):
    status: Literal["planning", "generating", "compose", "review", "rework", "delivered"]
    updatedAt: str = Field(max_length=40)


class PlanningStart(BaseModel):
    seriesIds: list[Annotated[str, Field(pattern=r"^[0-9a-f]{32}$")]] = Field(min_length=1, max_length=200)


class PlanningEdit(BaseModel):
    version: str = Field(pattern=r"^[0-9a-f]{32}$")
    draft: dict


class ProductTrash(BaseModel):
    product: str = Field(min_length=1, max_length=255)
    asset: str = Field(min_length=1, max_length=255)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class ImageModelEdit(BaseModel):
    quality: Optional[str] = None
    priceTier: PriceTier
    model: str = Field(min_length=1, max_length=100)


class CoverPlanningRequest(BaseModel):
    product: str = Field(min_length=1, max_length=255)
    idea: str = Field(default="", max_length=4000)


class PreviewRequest(BaseModel):
    source: str = Field(min_length=1, max_length=2048)


class RemakeRequest(CoverPlanningRequest):
    requestId: str = Field(pattern=r"^[0-9a-f]{32}$")
    source: str = Field(min_length=1, max_length=2048)
    count: int = Field(ge=1, le=100, strict=True)


class CoverPlanningCells(BaseModel):
    cells: list[Annotated[int, Field(ge=1, le=16, strict=True)]] = Field(min_length=1, max_length=16)


class CoverPlanningEntry(CoverPlanningRequest, CoverPlanningCells):
    pass


class AutoPublishingAccountInput(BaseModel):
    creatorId: str = Field(min_length=1, max_length=64)
    authSource: Literal["TIKTOK_SHOP_CREATOR", "TIKTOK_BUSINESS_ACCOUNT_API"]
    timeZone: str = Field(min_length=1, max_length=100)


class AutoPublishingPreviewInput(BaseModel):
    review: bool = True
    seriesIds: list[Annotated[str, Field(min_length=1, max_length=64)]] = Field(min_length=1, max_length=50)


class AutoPublishingMusicInput(BaseModel):
    id: str = Field(min_length=1, max_length=128)
    title: str = Field(default="", max_length=500)
    author: str = Field(default="", max_length=500)
    duration: str = Field(default="", max_length=32)


class AutoPublishingTaskInput(BaseModel):
    seriesId: str = Field(min_length=1, max_length=64)
    caption: str = Field(min_length=1, max_length=4000)
    productId: str = Field(min_length=1, max_length=128)
    productTitle: str = Field(min_length=1, max_length=30)
    isAiGenerated: bool = True
    music: Optional[AutoPublishingMusicInput] = None
    scheduledAt: Optional[str] = None


class AutoPublishingSubmitInput(BaseModel):
    accountId: str = Field(min_length=1, max_length=64)
    requestId: str = Field(min_length=1, max_length=64)
    tasks: list[AutoPublishingTaskInput] = Field(min_length=1, max_length=50)


def render_thumbnail(source: Path, cache: Path) -> Path:
    stat = source.stat()
    # A replacement at the same path must get a fresh preview after a rework.
    key = hashlib.sha256(os.fsencode(source) + f"|{stat.st_mtime_ns}|{stat.st_size}|alpha".encode()).hexdigest()
    target = cache / (key + ".webp")
    if target.is_file():
        return target
    cache.mkdir(parents=True, exist_ok=True)
    with Image.open(source) as original:
        original.draft("RGB", (540, 720))
        picture = ImageOps.exif_transpose(original)
        picture.thumbnail((540, 720), Image.Resampling.LANCZOS)
        has_alpha = "A" in picture.getbands() or (picture.mode == "P" and "transparency" in picture.info)
        mode = "RGBA" if has_alpha else "RGB"
        with tempfile.NamedTemporaryFile(dir=cache, delete=False) as temporary:
            name = temporary.name
        try:
            picture.convert(mode).save(name, format="WEBP", quality=82)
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
    previews = remake_previews.Previews(root)
    cache = root / ".dashboard" / "thumbs"
    product_writer = Lock()
    image_model_catalog = ImageModelCatalog()
    auto_publishing = AutoPublishingService(root)
    log = logging.getLogger("uvicorn.error")

    async def refresh():
        while True:
            await asyncio.sleep(3)
            try:
                await asyncio.to_thread(index.sync)
            except Exception:
                log.exception("看板本轮同步失败，将在下次同步时重试")

    async def publish_worker():
        while True:
            await asyncio.sleep(5)
            try:
                await asyncio.to_thread(auto_publishing.tick)
            except Exception:
                log.exception("自动发布轮询失败，将在下次重试")

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        await asyncio.to_thread(index.sync)
        try:
            await asyncio.to_thread(cover_planning.backfill_catalog, root)
        except (OSError, sqlite3.Error):
            log.exception("暂时无法补录既有封面编号")
        worker = asyncio.create_task(refresh())
        publisher = asyncio.create_task(publish_worker())
        if open_url:
            # Uvicorn starts accepting connections immediately after startup.
            asyncio.get_running_loop().call_later(0.3, open_browser, open_url)
        try:
            yield
        finally:
            worker.cancel()
            publisher.cancel()
            with suppress(asyncio.CancelledError):
                await worker
            with suppress(asyncio.CancelledError):
                await publisher

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])

    check_release = create_update_check(root)

    @app.get("/api/release-update")
    def release_update():
        return {"update": check_release()}

    @app.get("/api/health")
    def health():
        return {"app": "lingtu-local-board", "project": PROJECT_KEY}

    @app.get("/api/storyboard/library")
    def storyboard_materials(product: str):
        return storyboard_library.library(root,product)

    @app.post("/api/storyboard/favorite")
    def storyboard_favorite(entry: dict,request: Request):
        if request.headers.get("origin") != str(request.base_url).rstrip("/"):
            raise HTTPException(403,"请在本机工作台收藏")
        try:
            draft=normalize_draft(entry["draft"])
            if not any(isinstance(p,dict) and p.get("sketch") for p in draft["pages"]):
                raise ValueError("没有可收藏的分镜")
            storyboard_library.save_pattern(root,str(entry["product"])[:255],draft,"手动收藏")
            return {"ok":True}
        except (KeyError,TypeError,ValueError,OSError):
            raise HTTPException(422,"未能保存分镜，请核对草稿和目录权限") from None

    @app.get("/api/storyboard/draft/{series_id}")
    def storyboard_draft(series_id:str):
        return index.review_draft(series_id)

    @app.get("/api/storyboard/archive/{series_id}/{number}")
    def storyboard_archive(series_id:str,number:int):
        path=index.sketch_archive(series_id,number)
        if not path:
            raise HTTPException(404,"未找到已提交的分镜")
        return FileResponse(path,media_type="image/png",headers={"Cache-Control":"no-store"})

    @app.get("/api/storyboard/catalog")
    def storyboard_catalog():
        art=storyboard.art
        return dict(props=art.PROPS,hands=art.HANDS,poses=art.POSES,cameras=storyboard.SHOTS,
                    depths=storyboard.DEPTHS,actions=storyboard.ACTIONS)

    @app.post("/api/storyboard/preview")
    def storyboard_preview(entry: dict, request: Request, clean: bool=False, thumb: bool=False):
        if request.headers.get("origin") != str(request.base_url).rstrip("/"):
            raise HTTPException(403,"请在本机工作台查看分镜")
        try:
            return storyboard.preview(entry,clean,thumb)
        except (KeyError,TypeError,ValueError,OSError) as error:
            raise HTTPException(422,str(error)) from None

    @app.post("/api/storyboard/check")
    def storyboard_check(entry: dict, request: Request):
        if request.headers.get("origin") != str(request.base_url).rstrip("/"):
            raise HTTPException(403,"请在本机工作台检查分镜")
        try:
            return storyboard.preflight(normalize_draft(entry))
        except (KeyError,TypeError,ValueError,OSError) as error:
            raise HTTPException(422,str(error)) from None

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

    @app.get("/api/product-library/model")
    def product_model(product: str, view: str = "basic", yaw: int = 0, pitch: int = 0, roll: int = 0):
        try:
            return JSONResponse(product_models.render(root, product, view, yaw, pitch, roll),
                                headers={"Cache-Control": "no-store"})
        except (OSError, ValueError, TypeError, KeyError, ArithmeticError):
            raise HTTPException(422, "请核对商品目录及产品模型文件") from None

    @app.get("/api/product-library")
    def product_library():
        try:
            return JSONResponse({"products": read_products(root)}, headers={"Cache-Control": "no-store"})
        except OSError:
            raise HTTPException(503, "暂时无法读取本地产品素材") from None

    @app.get("/api/cover-planning")
    def cover_planning_groups():
        try:
            return JSONResponse({"groups": cover_planning.pending_groups(root)}, headers={"Cache-Control": "no-store"})
        except (OSError, sqlite3.Error):
            raise HTTPException(503, "暂时无法读取灵感创作") from None

    @app.get("/api/cover-planning/{grid_id}")
    def cover_grid(grid_id: str, candidates: bool = False):
        try:
            codes = cover_planning.available_codes(root, grid_id, cover_planning.cover_codes(root, grid_id))
            if candidates:
                codes = cover_planning.candidate_codes(root, grid_id, codes)
        except FileNotFoundError as error:
            raise HTTPException(404, str(error)) from None
        except (OSError, sqlite3.Error, cover_planning.GridConflict):
            raise HTTPException(503, "暂时无法读取封面编号") from None
        return JSONResponse({"cells": sorted(codes), "codes": codes}, headers={"Cache-Control": "no-store"})

    @app.get("/api/cover-planning/by-code/{code}")
    def find_cover(code: str):
        try:
            return cover_planning.cover_by_code(root, code)
        except FileNotFoundError as error:
            raise HTTPException(404, str(error)) from None
        except (OSError, sqlite3.Error):
            raise HTTPException(503, "暂时无法查询封面编号") from None

    @app.post("/api/cover-planning/{grid_id}/request")
    def save_cover_request(grid_id: str, entry: CoverPlanningRequest, request: Request):
        origin = str(request.base_url).rstrip("/")
        if request.headers.get("origin") != origin:
            raise HTTPException(403, "请通过本机工作台创建封面任务")
        try:
            return {"taskFile": cover_planning.save_request(root, grid_id, entry.product, entry.idea.strip(), origin)}
        except FileNotFoundError as error:
            raise HTTPException(404, str(error)) from None
        except cover_planning.GridConflict as error:
            raise HTTPException(409, str(error)) from None
        except json.JSONDecodeError:
            raise HTTPException(503, "暂时无法读取封面任务文件") from None
        except ValueError as error:
            raise HTTPException(422, str(error)) from None
        except OSError:
            raise HTTPException(503, "暂时无法保存封面任务") from None

    @app.put("/api/cover-planning/{grid_id}")
    async def upload_cover_grid(grid_id: str, request: Request):
        if request.headers.get("origin") != str(request.base_url).rstrip("/"):
            raise HTTPException(403, "请通过本机工作台上传封面合集")
        encoded_captions = request.headers.get("X-Cover-Captions")
        captions = None
        if encoded_captions is not None:
            try:
                if len(encoded_captions) > 6144:
                    raise ValueError
                captions = json.loads(base64.b64decode(encoded_captions, validate=True).decode("utf-8"))
                if captions is None:
                    raise ValueError
            except ValueError:
                raise HTTPException(422, "无法读取封面文案，请使用工作台任务脚本上传") from None
        content = bytearray()
        async for chunk in request.stream():
            if len(content) + len(chunk) > cover_planning.MAX_UPLOAD_BYTES:
                raise HTTPException(413, "请上传 25 MB 以内的封面合集")
            content.extend(chunk)
        try:
            codes = await run_in_threadpool(cover_planning.save_grid, root, grid_id, content, captions)
            codes = cover_planning.available_codes(root, grid_id, codes)
        except FileNotFoundError as error:
            raise HTTPException(404, str(error)) from None
        except cover_planning.GridConflict as error:
            raise HTTPException(409, str(error)) from None
        except ValueError as error:
            raise HTTPException(422, str(error)) from None
        except (OSError, sqlite3.Error):
            raise HTTPException(503, "暂时无法保存封面，请重试") from None
        return {"cells": sorted(codes), "codes": codes}

    @app.post("/api/cover-planning/{grid_id}/trash")
    def trash_cover_cells(grid_id: str, entry: CoverPlanningCells, request: Request):
        if request.headers.get("origin") != str(request.base_url).rstrip("/"):
            raise HTTPException(403, "请从本机工作台移除候选封面")
        try:
            removed = cover_planning.trash_cells(root, grid_id, entry.cells, trash_paths)
        except FileNotFoundError as error:
            raise HTTPException(404, str(error)) from None
        except cover_planning.GridConflict as error:
            raise HTTPException(409, str(error)) from None
        except ValueError as error:
            raise HTTPException(422, str(error)) from None
        except (OSError, sqlite3.Error):
            log.exception("候选封面移到废纸篓失败")
            raise HTTPException(503, "暂时无法将候选封面移到废纸篓，请重试") from None
        return {"removed": removed}

    @app.get("/api/cover-planning/{grid_id}/cells/{cell}")
    def cover_grid_cell(grid_id: str, cell: int, thumb: bool = False, preview: bool = False):
        try:
            image = (cover_planning.cell_preview if preview else cover_planning.cell_image)(root, grid_id, cell)
            if thumb:
                return FileResponse(render_thumbnail(image, cache), media_type="image/webp",
                                    headers={"Cache-Control": "no-cache"})
        except FileNotFoundError as error:
            raise HTTPException(404, str(error)) from None
        except (OSError, Image.DecompressionBombError):
            raise HTTPException(422, "封面暂时无法预览") from None
        return FileResponse(image, media_type="image/jpeg", headers={"Cache-Control": "no-cache"})

    @app.post("/api/cover-planning/{grid_id}/enter")
    def enter_cover_planning(grid_id: str, entry: CoverPlanningEntry, request: Request):
        if request.headers.get("origin") != str(request.base_url).rstrip("/"):
            raise HTTPException(403, "请在本机工作台登记策划")
        try:
            batch_id, added = cover_planning.register_batch(root, grid_id, entry.product, entry.idea.strip(), entry.cells)
            index.sync()
            return {"batchId": batch_id, "added": added, "board": index.snapshot()}
        except FileNotFoundError as error:
            raise HTTPException(404, str(error)) from None
        except cover_planning.GridConflict as error:
            raise HTTPException(409, str(error)) from None
        except ValueError as error:
            raise HTTPException(422, str(error)) from None
        except (OSError, sqlite3.Error):
            raise HTTPException(503, "暂时无法更新任务中心，请重试") from None

    @app.get("/api/remakes/aliases")
    def archived_sources():
        return remake_previews.local_cases(root)[0]

    @app.post("/api/remakes/preview")
    def remake_preview(entry: PreviewRequest, request: Request):
        if request.headers.get("origin") != str(request.base_url).rstrip("/"):
            raise HTTPException(403, "请在本机工作台查看案例")
        try:
            return previews.get(entry.source.strip())
        except (OSError, ValueError, TypeError, KeyError, IndexError, AttributeError,
                Image.DecompressionBombError):
            raise HTTPException(422, "暂时无法读取原帖预览") from None

    @app.post("/api/remakes/details")
    def remake_details(entry: PreviewRequest, request: Request):
        if request.headers.get("origin") != str(request.base_url).rstrip("/"):
            raise HTTPException(403, "请在本机工作台查看案例")
        try:
            return previews.details(entry.source.strip())
        except (OSError, ValueError, TypeError, KeyError, IndexError, AttributeError, Image.DecompressionBombError):
            raise HTTPException(422, "暂时无法读取原帖信息") from None

    @app.get("/api/remakes/videos/{post_id}")
    def remake_video(post_id: str):
        if not (post_id.isascii() and post_id.isdigit() and len(post_id) <= 24):
            raise HTTPException(404, "未找到案例视频")
        _, video = remake_previews.video_archive(root, post_id)
        if not video:
            raise HTTPException(404, "未找到案例视频")
        return FileResponse(video, media_type="video/mp4", headers={"Cache-Control": "private"})

    @app.get("/api/remakes/covers/{key}")
    def remake_thumbnail(key: str):
        if not (key.isascii() and key.isalnum() and len(key) <= 64):
            raise HTTPException(404, "未找到案例首图")
        path = previews.cache / (key + ".webp")
        if not path.is_file() or path.is_symlink():
            raise HTTPException(404, "未找到案例首图")
        return FileResponse(path, media_type="image/webp", headers={"Cache-Control": "private, max-age=86400"})

    @app.get("/api/remakes/covers/{key}/pages/{number}")
    def remake_page(key: str, number: int):
        try:
            path = previews.page(key, number)
        except (OSError, ValueError, TypeError, KeyError, IndexError, AttributeError,
                Image.DecompressionBombError):
            raise HTTPException(404, "暂时无法读取这张原帖图片") from None
        return FileResponse(path, media_type="image/webp", headers={"Cache-Control": "private, max-age=86400"})

    @app.post("/api/remakes/hide")
    def hide_remakes(ids: Annotated[list[str], Field(min_length=1)], request: Request):
        if request.headers.get("origin") != str(request.base_url).rstrip("/"):
            raise HTTPException(403, "请从本机工作台删除案例")
        try:
            index.hide_remake_batches(ids)
            return index.snapshot()
        except sqlite3.Error:
            raise HTTPException(503, "暂时无法删除案例，请重试") from None

    @app.post("/api/remakes")
    def create_remake(entry: RemakeRequest, request: Request):
        if request.headers.get("origin") != str(request.base_url).rstrip("/"):
            raise HTTPException(403, "请在本机工作台登记复刻任务")
        try:
            batch_id = register_remake(root, entry.requestId, entry.product, entry.source, entry.count, entry.idea)
            index.sync()
            return {"batchId": batch_id, "board": index.snapshot()}
        except ValueError as error:
            raise HTTPException(422, str(error)) from None
        except (OSError, sqlite3.Error):
            raise HTTPException(503, "暂时无法更新任务中心，请重试") from None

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

    @app.get("/api/image-model")
    def image_model(priceTier: Optional[PriceTier] = None):
        try:
            model = selected_spec(root)
        except (OSError, ValueError):
            raise HTTPException(503, "无法读取生图模型设置") from None
        return JSONResponse(model_settings(model, image_model_catalog, priceTier), headers={"Cache-Control": "no-store"})

    @app.put("/api/image-model")
    def edit_image_model(selection: ImageModelEdit, request: Request):
        if request.headers.get("origin") != str(request.base_url).rstrip("/"):
            raise HTTPException(403, "请从本机工作台切换生图模型")
        options = image_model_catalog.available_models(selection.priceTier)
        if options is None:
            raise HTTPException(503, "请检查 CLI 授权并确认已升级至 preview.59 或更高版本")
        spec = selection.model_dump(exclude_none=True)
        if not any(option["spec"] == spec for option in options):
            raise HTTPException(422, "该模型或画质已不可用，请刷新后重新选择")
        try:
            save_model(root, spec)
        except OSError:
            raise HTTPException(503, "无法保存生图模型，请重试") from None
        return model_settings(spec, image_model_catalog)

    hall = creator_tasks.install(app, root, index)

    @app.get("/api/creator-hall")
    def creator_hall(page: int = Query(default=1, ge=1, le=100001)):
        result = read_creator_hall(page)
        if result["state"] == "enabled":
            result["tasks"] = hall.tasks(result["accountId"], result.get("productStats"))
            if cli := os.getenv("LINGTU_LOCAL_DELIVERY_CLI"):
                local = read_creator_hall(1, development_cli=cli)
                result["developmentDeliveries"] = local.get("deliveries")
                result["developmentDirectionProducts"] = local.get("directionProducts", [])
        return JSONResponse(result, headers={"Cache-Control": "no-store"})

    @app.get("/api/cli-authorizations")
    def cli_authorizations():
        return JSONResponse(read_cli_authorizations(), headers={"Cache-Control": "no-store"})

    def check_publishing_origin(request: Request):
        if request.headers.get("origin") != str(request.base_url).rstrip("/"):
            raise HTTPException(403, "请在本机工作台操作自动发布")

    @app.get("/api/auto-publishing/accounts")
    def auto_publishing_accounts():
        try:
            return JSONResponse(auto_publishing.list_settings(), headers={"Cache-Control": "no-store"})
        except sqlite3.Error:
            raise HTTPException(503, "暂时无法读取发布帐号") from None

    @app.get("/api/auto-publishing/accounts/photo-permissions")
    def auto_publishing_photo_permissions():
        try:
            return JSONResponse(auto_publishing.photo_permissions(), headers={"Cache-Control": "no-store"})
        except sqlite3.Error:
            raise HTTPException(503, "暂时无法检查图文权限") from None

    @app.get("/api/auto-publishing/remote-accounts")
    def auto_publishing_remote_accounts(shop_photo_only: bool = False):
        try:
            return JSONResponse(
                auto_publishing.list_remote_accounts(shop_photo_only=shop_photo_only),
                headers={"Cache-Control": "no-store"},
            )
        except PublishingError as error:
            raise HTTPException(error.status_code, error.message) from None

    @app.post("/api/auto-publishing/accounts")
    def add_auto_publishing_account(entry: AutoPublishingAccountInput, request: Request):
        check_publishing_origin(request)
        try:
            return auto_publishing.save_account(
                creator_id=entry.creatorId,
                auth_source=entry.authSource,
                time_zone=entry.timeZone,
            )
        except PublishingError as error:
            raise HTTPException(error.status_code, error.message) from None
        except sqlite3.Error:
            raise HTTPException(503, "暂时无法保存发布帐号") from None

    @app.patch("/api/auto-publishing/accounts/{account_id}")
    def edit_auto_publishing_account(account_id: str, entry: AutoPublishingAccountInput, request: Request):
        check_publishing_origin(request)
        try:
            return auto_publishing.save_account(
                creator_id=entry.creatorId,
                auth_source=entry.authSource,
                time_zone=entry.timeZone,
                account_id=account_id,
            )
        except PublishingError as error:
            raise HTTPException(error.status_code, error.message) from None
        except sqlite3.Error:
            raise HTTPException(503, "暂时无法保存发布帐号") from None

    @app.delete("/api/auto-publishing/accounts/{account_id}")
    def delete_auto_publishing_account(account_id: str, request: Request):
        check_publishing_origin(request)
        try:
            return auto_publishing.delete_account(account_id)
        except sqlite3.Error:
            raise HTTPException(503, "暂时无法移除发布帐号") from None

    @app.post("/api/auto-publishing/preview")
    def preview_auto_publishing(entry: AutoPublishingPreviewInput, request: Request):
        check_publishing_origin(request)
        try:
            return JSONResponse(
                auto_publishing.preview(index, entry.seriesIds, review=entry.review),
                headers={"Cache-Control": "no-store"},
            )
        except PublishingError as error:
            raise HTTPException(error.status_code, error.message) from None
        except sqlite3.Error:
            raise HTTPException(503, "暂时无法读取待发布成品") from None

    @app.get("/api/auto-publishing/music")
    def search_auto_publishing_music(
        accountId: str = Query(..., min_length=1, max_length=64),
        keyword: str = Query(..., min_length=1, max_length=100),
        pageToken: Optional[str] = Query(default=None, max_length=2048),
        searchId: Optional[str] = Query(default=None, max_length=2048),
    ):
        try:
            return JSONResponse(
                auto_publishing.search_music(
                    accountId,
                    keyword,
                    page_token=pageToken,
                    search_id=searchId,
                ),
                headers={"Cache-Control": "no-store"},
            )
        except PublishingError as error:
            raise HTTPException(error.status_code, error.message) from None

    @app.post("/api/auto-publishing/submit")
    async def submit_auto_publishing(entry: AutoPublishingSubmitInput, request: Request):
        check_publishing_origin(request)
        try:
            result = await run_in_threadpool(auto_publishing.submit, index, entry.model_dump())
        except PublishingError as error:
            raise HTTPException(error.status_code, error.message) from None
        except sqlite3.Error:
            raise HTTPException(503, "暂时无法提交发布任务") from None
        asyncio.create_task(asyncio.to_thread(auto_publishing.tick))
        return JSONResponse(result, headers={"Cache-Control": "no-store"})

    @app.get("/api/auto-publishing/records")
    def auto_publishing_records(
        page: int = Query(default=1, ge=1),
        pageSize: int = Query(default=20, ge=1, le=100),
    ):
        try:
            return JSONResponse(
                auto_publishing.list_records(page=page, page_size=pageSize),
                headers={"Cache-Control": "no-store"},
            )
        except sqlite3.Error:
            raise HTTPException(503, "暂时无法读取发布记录") from None

    @app.post("/api/auto-publishing/records/{record_id}/reconcile")
    def reconcile_auto_publishing_record(record_id: str, request: Request):
        check_publishing_origin(request)
        try:
            return JSONResponse(
                auto_publishing.reconcile(record_id),
                headers={"Cache-Control": "no-store"},
            )
        except PublishingError as error:
            raise HTTPException(error.status_code, error.message) from None
        except sqlite3.Error:
            raise HTTPException(503, "暂时无法核对发布记录") from None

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

    @app.put("/api/series/{series_id}/label")
    def edit_delivery_label(series_id: str, edit: DeliveryLabelEdit, request: Request):
        if request.headers.get("origin") != str(request.base_url).rstrip("/"):
            raise HTTPException(403, "请从本机交付内容编辑标签")
        try:
            return index.save_delivery_label(series_id, edit.label.strip())
        except LookupError as error:
            raise HTTPException(404, str(error)) from None
        except sqlite3.Error:
            log.exception("成品标签保存失败")
            raise HTTPException(503, "暂时无法保存标签，请重试") from None

    @app.post("/api/series/{series_id}/trash")
    def trash_series(series_id: str, request: Request, updated_at: str = Query(..., max_length=40)):
        if request.headers.get("origin") != str(request.base_url).rstrip("/"):
            raise HTTPException(403, "请从本机交付内容移除图文")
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
            raise HTTPException(403, "请从本机交付内容移除图文")
        try:
            return index.trash_deliveries(entries, move_to_trash)
        except (OSError, sqlite3.Error):
            log.exception("批量移到废纸篓失败")
            raise HTTPException(503, "批量移除中断，请刷新后查看结果") from None

    @app.post("/api/series/copy")
    def copy_batch(ids: Annotated[list[str], Field(min_length=1)], request: Request):
        if request.headers.get("origin") != str(request.base_url).rstrip("/"):
            raise HTTPException(403, "请从本机交付内容复制图文")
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
            raise HTTPException(403, "请从本机任务中心移除图文")
        try:
            return index.remove_progress({key: (item.status, item.updatedAt) for key, item in entries.items()})
        except (OSError, ValueError, sqlite3.Error):
            log.exception("任务中心移除中断")
            raise HTTPException(503, "移除中断，请刷新后查看结果") from None

    def update_planning(request, series_ids, draft=None, version=None):
        if request.headers.get("origin") != str(request.base_url).rstrip("/"):
            raise HTTPException(403, "请在本机工作台操作策划")
        try:
            edit = normalize_draft(draft) if draft is not None else None
            return index.update_planning(series_ids, edit, version)
        except ReviewConflict as error:
            raise HTTPException(409, str(error)) from None
        except ValueError as error:
            raise HTTPException(422, str(error)) from None
        except (OSError, sqlite3.Error):
            raise HTTPException(503, "暂时无法保存策划，请刷新后重试") from None

    @app.post("/api/progress/planning/start")
    def start_planning(entry: PlanningStart, request: Request):
        return update_planning(request, dict.fromkeys(entry.seriesIds))

    @app.put("/api/progress/planning/{series_id}")
    def edit_planning(series_id: str, entry: PlanningEdit, request: Request):
        return update_planning(request, [series_id], entry.draft, entry.version)

    @app.post("/api/progress/trash")
    def trash_progress(entries: dict[str, ProgressRemoval], request: Request):
        if request.headers.get("origin") != str(request.base_url).rstrip("/"):
            raise HTTPException(403, "请从本机任务中心删除图文")
        try:
            return index.remove_progress({key: (item.status, item.updatedAt) for key, item in entries.items()},
                                         move_to_trash=move_to_trash)
        except (OSError, ValueError, sqlite3.Error):
            log.exception("生成任务移到废纸篓失败")
            raise HTTPException(503, "删除中断，请刷新后查看结果") from None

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

    if Path(__file__).with_name("_local").joinpath("__init__.py").is_file():
        from _local import register
        register(app, root, index.db, render_thumbnail)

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
