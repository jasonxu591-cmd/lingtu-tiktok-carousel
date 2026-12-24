"""Save a shared merchant product in the local product library."""

import hashlib
import io
import json
import os
import re
import sqlite3
import subprocess
import sys
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

from fastapi import HTTPException, Response
from PIL import Image

from cover_planning import MAX_PIXELS
from product_library import INDEX, MERCHANT_DOCUMENT, product_folder, read_index, rows, text


PREVIEW = "AI参考图/选图预览.jpg"
IMAGE_EXTENSIONS = {"JPEG": ".jpg", "PNG": ".png", "WEBP": ".webp"}
PREVIEW_SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "build_preview.py"
TOKEN_PATTERN = r"^[2-9A-HJ-NP-Za-hj-np-z]{8}$"
MAX_REFERENCE_BYTES = 10 * 1024 * 1024
MEDIA_TYPES = {"image/jpeg", "image/png", "image/webp"}


class NoRedirects(HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, message, headers, new_url):
        return None


def creative_request(action, token, **payload):
    token = token.strip().upper()
    if not re.fullmatch(TOKEN_PATTERN, token):
        raise HTTPException(400, "请输入 8 位商家分享码")
    origin = "http://127.0.0.1:3459" if os.environ.get("LINGTU_COVER_PUSH_LOCAL") == "1" else "https://create.ailingtu.cn"
    request = Request(
        origin + "/api/recommended-covers/receive",
        data=json.dumps({"action": action, "token": token, **payload}, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with build_opener(NoRedirects()).open(request, timeout=45) as remote:
            if action == "reference":
                mime = remote.headers.get_content_type()
                content = remote.read(MAX_REFERENCE_BYTES + 1)
                if mime not in MEDIA_TYPES or len(content) > MAX_REFERENCE_BYTES:
                    raise HTTPException(502, "暂时无法读取这张商品参考图")
                return Response(content, media_type=mime, headers={
                    "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff",
                })
            return json.loads(remote.read(1024 * 1024))
    except HTTPError as error:
        with error:
            try:
                detail = json.loads(error.read(4096)).get("error")
            except (ValueError, AttributeError):
                detail = None
        if error.code in {400, 403, 404, 409, 413, 429}:
            if not isinstance(detail, str) and error.code == 404:
                detail = "灵途代做的分享接口暂不可用，请检查对应服务"
            raise HTTPException(error.code, detail if isinstance(detail, str) else "灵途代做暂时无法处理本次请求") from None
        raise HTTPException(502, "灵途代做暂时不可用，请稍后重试") from None
    except (URLError, OSError, ValueError):
        raise HTTPException(502, "暂时无法连接灵途代做，请稍后重试") from None


def folder_name(product):
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f\x7f]', " ", product).strip(" .")
    name = " ".join(name.split()).encode("utf-8")[:200].decode("utf-8", errors="ignore").rstrip(" .")
    if re.fullmatch(r"(?i)(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\..*)?", name):
        name = "商家产品 " + name
    return name or "商家产品"


def existing_import(library, fingerprint):
    for entry in library.iterdir():
        if entry.name.startswith(".") or entry.is_symlink() or not entry.is_dir():
            continue
        try:
            if read_index(entry).get("merchant_import") == fingerprint:
                return entry.name
        except (OSError, RuntimeError, ValueError):
            continue
    return None


def save_images(stage, token, images, *, load=None):
    assets = []
    seen = set()
    for shared in images:
        image_id = text(shared.get("id"))
        if not image_id:
            raise HTTPException(502, "商家参考图信息不完整，请重新读取")
        content = load(image_id) if load else creative_request("reference", token, imageId=image_id).body
        digest = hashlib.sha256(content).hexdigest()
        if digest in seen:
            continue
        seen.add(digest)
        try:
            with Image.open(io.BytesIO(content), formats=list(IMAGE_EXTENSIONS)) as image:
                if image.width * image.height > MAX_PIXELS:
                    raise ValueError("image too large")
                extension = IMAGE_EXTENSIONS[image.format]
                dimensions = list(image.size)
                image.load()
        except (OSError, ValueError, Image.DecompressionBombError):
            raise HTTPException(502, "有一张商家参考图无法读取，产品尚未保存") from None
        identifier = f"SH{len(assets) + 1:02d}"
        relative = f"AI参考图/商家参考图/{identifier}{extension}"
        path = stage / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        assets.append({
            "id": identifier, "title": text(shared.get("title")) or f"商家参考图 {len(assets) + 1}",
            "path": relative, "sources": [], "color": None, "view": "商家分享",
            "uses": ["资料核对"], "use_mode": "资料核对", "dimensions": dimensions, "sha256": digest,
        })
    return assets


def write_library(stage, product, fingerprint, document, assets):
    groups = ["product_references"] if assets else []
    index = {
        "schema_version": 1, "product": product, "relative_to_index": "..",
        "asset_groups": groups, "preview_groups": groups, "preview": PREVIEW if assets else "",
        "confirmed": {}, "pending": {}, "page_lookup": [], "merchant_import": fingerprint,
    }
    if assets:
        index["product_references"] = assets
    path = stage / INDEX
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(index, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    source = stage / MERCHANT_DOCUMENT
    source.parent.mkdir(parents=True, exist_ok=True)
    if document.strip():
        source.write_bytes(document.encode("utf-8"))
    links = [f"[素材索引]({INDEX})"]
    if assets:
        links.append(f"[选图预览]({PREVIEW})")
    if document.strip():
        links.append(f"[商家产品文档]({MERCHANT_DOCUMENT})")
    source_note = "灵途代做商家分享。参考图供资料核对。"
    if any(a["use_mode"] == "商家图辅助参考" for a in assets):
        source_note = ("灵途代做任务广场。仅用于本商品原创封面，不外传、不投稿原图。"
                       "生图前逐张核对，裁去可辨认的人脸。无法安全裁切的图片仅供资料核对。")
    (stage / "产品素材清单.md").write_text(
        f"# {product}｜产品素材清单\n\n## 从哪开始\n\n{' · '.join(links)}\n\n"
        "## 确认与待确认\n\n## 按页面选图\n\n"
        "| 页面用途 | 款式或色款 | 首选 | 备选 | 用法 |\n| --- | --- | --- | --- | --- |\n\n"
        f"## 素材分类与来源\n\n{source_note}\n\n## 后续可补拍\n\n暂无\n",
        encoding="utf-8",
    )
    if assets:
        subprocess.run([sys.executable, str(PREVIEW_SCRIPT), str(stage)],
                       check=True, capture_output=True, timeout=45)


def save_merchant_product(root, token):
    target = creative_request("verify", token)
    organization_name = text(target.get("organizationName"))
    product_name = text(target.get("productName"))
    if not product_name:
        raise ValueError("分享码未返回产品档案")
    expires_at = target.get("expiresAt")
    if target.get("used") or (expires_at and
            datetime.fromisoformat(expires_at.replace("Z", "+00:00")) <= datetime.now(timezone.utc)):
        raise HTTPException(409, "分享码已失效，请重新读取")
    document = target.get("document")
    document = document if isinstance(document, str) else ""
    images = rows(target.get("images"))
    if not document.strip() and not images:
        raise HTTPException(409, "这个产品没有可保存的文档或参考图")
    fingerprint = hashlib.sha256(json.dumps(
        [organization_name, product_name, document, images], sort_keys=True, ensure_ascii=False,
    ).encode("utf-8")).hexdigest()

    (root / "产品素材").mkdir(exist_ok=True)
    library = product_folder(root)
    if library is None:
        raise OSError("local product library unavailable")
    if saved := existing_import(library, fingerprint):
        return {"product": saved, "existing": True}

    state = root / ".dashboard"
    state.mkdir(exist_ok=True)
    with TemporaryDirectory(prefix=".merchant-import-", dir=library) as temporary:
        stage = Path(temporary) / "product"
        stage.mkdir()
        assets = save_images(stage, token, images)
        return publish_product(library, state, stage, product_name, fingerprint, document, assets)


def publish_product(library, state, stage, product_name, fingerprint, document, assets):
    # Separate AI sessions can download concurrently. Serialize publication and name selection.
    with closing(sqlite3.connect(state / "merchant-import.sqlite3", timeout=60)) as lock:
        lock.execute("BEGIN IMMEDIATE")
        if saved := existing_import(library, fingerprint):
            return {"product": saved, "existing": True}
        base_name = folder_name(product_name)
        name, number = base_name, 2
        while os.path.lexists(library / name):
            name = f"{base_name} ({number})"
            number += 1
        if stage.name != name:
            stage = stage.rename(stage.with_name(name))
        write_library(stage, name, fingerprint, document, assets)
        if any(a["use_mode"] == "商家图辅助参考" for a in assets):
            subprocess.run([sys.executable, str(PREVIEW_SCRIPT.with_name("check_library.py")), str(stage)],
                           check=True, capture_output=True, timeout=45)
        stage.rename(library / name)
        return {"product": name, "existing": False}


def main():
    root = Path(os.environ.get("LINGTU_BOARD_ROOT") or Path(__file__).resolve().parents[1]).resolve()
    token = sys.stdin.readline().strip()
    try:
        result = save_merchant_product(root, token)
    except HTTPException as error:
        sys.exit(error.detail)
    except (OSError, ValueError, sqlite3.Error, subprocess.SubprocessError):
        sys.exit("暂时无法保存完整产品资料，请重试")
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
