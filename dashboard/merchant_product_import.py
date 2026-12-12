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

from fastapi import HTTPException
from PIL import Image

from cover_planning import MAX_PIXELS
from product_library import INDEX, MERCHANT_DOCUMENT, product_folder, read_index, rows, text
from recommended_cover_push import creative_request


PREVIEW = "AI参考图/选图预览.jpg"
IMAGE_EXTENSIONS = {"JPEG": ".jpg", "PNG": ".png", "WEBP": ".webp"}
PREVIEW_SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "build_preview.py"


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


def save_images(stage, token, images):
    assets = []
    seen = set()
    for shared in images:
        image_id = text(shared.get("id"))
        if not image_id:
            raise HTTPException(502, "商家参考图信息不完整，请重新读取")
        content = creative_request("reference", token, imageId=image_id).body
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
    (stage / "产品素材清单.md").write_text(
        f"# {product}｜产品素材清单\n\n## 从哪开始\n\n{' · '.join(links)}\n\n"
        "## 确认与待确认\n\n## 按页面选图\n\n"
        "| 页面用途 | 款式或色款 | 首选 | 备选 | 用法 |\n| --- | --- | --- | --- | --- |\n\n"
        "## 素材分类与来源\n\n灵途创作商家分享。参考图供资料核对。\n\n## 后续可补拍\n\n暂无\n",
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
