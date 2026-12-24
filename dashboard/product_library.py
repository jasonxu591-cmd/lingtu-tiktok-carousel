"""Read the product library directly from the local material indexes."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import unquote, urlsplit


INDEX = "AI参考图/素材索引.json"
MERCHANT_DOCUMENT = "来源素材/商家分享/产品文档.md"
ARCHIVED = {"archived", "superseded", "已归档", "已替换"}
HIDDEN_MODES = {"archive_only", "仅归档", "仅预览", "选图预览"}
IMAGE_MEDIA_TYPES = {
    ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp",
    ".heic": "image/heic", ".heif": "image/heif",
}
MARKDOWN_LINK = re.compile(r"\[([^\]\n]+)\]\(\s*(?:<([^>\n]+)>|([^\s)]+))\s*\)")


def product_folder(root: Path, name: str = "") -> Path | None:
    library = root / "产品素材"
    if library.is_symlink() or not library.is_dir():
        return None
    if not name:
        return library
    if name.startswith(".") or Path(name).name != name:
        return None
    folder = library / name
    return folder if folder.is_dir() and not folder.is_symlink() else None


def local_file(folder: Path, relative: str) -> Path | None:
    if Path(relative).is_absolute():
        return None
    path = (folder / relative).resolve()
    return path if path.is_relative_to(folder) and path.is_file() else None


def read_index(folder: Path) -> dict:
    path = local_file(folder, INDEX)
    data = json.loads(path.read_text(encoding="utf-8-sig")) if path else {}
    if not isinstance(data, dict) or not isinstance(data.get("asset_groups", []), list):
        raise ValueError("素材索引格式有误")
    return data


def text(value) -> str:
    return value.strip() if isinstance(value, str) else ""


def strings(value) -> list[str]:
    return [item for item in value if isinstance(item, str) and item.strip()] if isinstance(value, list) else []


def rows(value) -> list[dict]:
    return [row for row in value if isinstance(row, dict)] if isinstance(value, list) else []


def indexed_assets(data: dict):
    for group in strings(data.get("asset_groups")):
        for row in rows(data.get(group)):
            if (text(row.get("id")) and text(row.get("path"))
                    and text(row.get("status")) not in ARCHIVED and text(row.get("use_mode")) not in HIDDEN_MODES):
                yield row


def pending_items(value) -> list[dict]:
    if not isinstance(value, dict):
        return []
    items = []
    for title, entry in value.items():
        if isinstance(entry, dict):
            detail = "；".join(part for part in map(text, entry.values()) if part)
        else:
            detail = text(entry) or "；".join(strings(entry))
        items.append({"title": title, "detail": detail})
    return items


def catalog_sections(folder: Path) -> dict[str, str]:
    path = local_file(folder, "产品素材清单.md")
    if not path:
        return {}
    headings = re.split(r"^##[ \t]+([^\n]+)\n", path.read_text(encoding="utf-8-sig"), flags=re.M)
    return {heading.strip(): content.strip() for heading, content in zip(headings[1::2], headings[2::2])}


def product_description(folder: Path, catalog: dict[str, str]) -> str:
    for _, enclosed, plain in MARKDOWN_LINK.findall(catalog.get("从哪开始", "")):
        relative = unquote(enclosed or plain)
        if re.fullmatch(r"来源素材/[^/]+/产品文档\.md", relative):
            if document := local_file(folder, relative):
                return document.read_bytes().decode("utf-8")
    return catalog.get("确认与待确认", "")


def fact_text(value) -> str:
    if isinstance(value, dict):
        if note := text(value.get("note")):
            return note
        return "；".join(f"{key}：{detail}" for key, entry in value.items() if (detail := fact_text(entry)))
    if isinstance(value, list):
        return "、".join(detail for entry in value if (detail := fact_text(entry)))
    if type(value) in (int, float):
        return str(value)
    return text(value)


def confirmed_items(value) -> list[dict]:
    if not isinstance(value, dict):
        return []
    return [{"title": key, "detail": detail} for key, entry in value.items() if (detail := fact_text(entry))]


def product_type(value) -> str:
    return "digital" if text(value).lower() in {"digital", "virtual", "software"} else "physical"


def brand_profile(value) -> dict | None:
    if not isinstance(value, dict):
        return None
    profile = {
        "display_name_en": text(value.get("display_name_en")),
        "display_name_zh": text(value.get("display_name_zh")),
        "website": text(value.get("website")),
        "category": text(value.get("category")),
        "brand_colors": strings(value.get("brand_colors")),
    }
    return profile if any(profile.values()) else None


def asset_details(folder: Path, row: dict) -> dict:
    relative = row["path"]
    name = Path(relative).name
    asset_id = row["id"]
    title = Path(name).stem.removeprefix(asset_id + "-")
    sources = [
        {"index": number, "name": path.name, "format": path.suffix.lstrip(".").upper()}
        for number, source in enumerate(strings(row.get("sources")))
        if (path := local_file(folder, source)) and path.suffix.lower() in IMAGE_MEDIA_TYPES
    ]
    return {
        "id": asset_id,
        "title": text(row.get("title")) or title,
        "color": text(row.get("color")),
        "view": text(row.get("view")),
        "mode": text(row.get("use_mode")),
        "render_policy": text(row.get("render_policy")),
        "feature": text(row.get("feature")),
        "platform": text(row.get("platform")),
        "asset_kind": text(row.get("asset_kind")),
        "note": text(row.get("note")),
        "features": strings(row.get("features")),
        "limitations": strings(row.get("limitations")),
        "uses": strings(row.get("uses")),
        "dimensions": row.get("dimensions") if isinstance(row.get("dimensions"), list) else None,
        "available": bool(local_file(folder, relative)),
        "sources": sources,
        "sha256": text(row.get("sha256")),
    }


def read_products(root: Path) -> list[dict]:
    library = product_folder(root)
    if library is None:
        return []
    products = []
    for folder in sorted(library.iterdir()):
        if folder.name.startswith(".") or not folder.is_dir() or folder.is_symlink():
            continue
        result = {"id": folder.name, "product_type": "physical", "brand_profile": None,
                  "assets": [], "routes": [], "pending": [],
                  "confirmed": [], "description": "", "reshoot": ""}
        try:
            data = read_index(folder)
            catalog = catalog_sections(folder)
            result.update(
                product_type=product_type(data.get("product_type")),
                brand_profile=brand_profile(data.get("brand_profile")),
                assets=[asset_details(folder, row) for row in indexed_assets(data)],
                routes=[
                    {"page": text(route.get("page")), "color": text(route.get("color")),
                     "model": text(route.get("model")), "use": text(route.get("use")),
                     "primary": strings(route.get("primary")), "optional": strings(route.get("optional"))}
                    for route in rows(data.get("page_lookup")) if text(route.get("page"))
                ],
                pending=pending_items(data.get("pending")),
                confirmed=confirmed_items(data.get("confirmed")),
                description=product_description(folder, catalog),
                reshoot=catalog.get("后续可补拍", ""),
            )
        except (OSError, RuntimeError, ValueError):
            result["issue"] = "该产品的素材索引或清单暂时无法读取"
        products.append(result)
    return products


def find_image(root: Path, product: str, asset_id: str, source: int | None) -> Path | None:
    folder = product_folder(root, product) if product else None
    if not folder:
        return None
    row = next((row for row in indexed_assets(read_index(folder)) if row["id"] == asset_id), None)
    if row is None:
        return None
    if source is None:
        path = local_file(folder, row["path"])
    else:
        sources = strings(row.get("sources"))
        path = local_file(folder, sources[source]) if 0 <= source < len(sources) else None
    return path if path and path.suffix.lower() in IMAGE_MEDIA_TYPES else None


def trash_catalog_links(folder: Path, content: str, image: Path) -> str:
    def replace(match: re.Match) -> str:
        url = urlsplit(match[2] or match[3])
        if not url.scheme and not url.netloc and local_file(folder, unquote(url.path)) == image:
            return match[1] + "（已移到废纸篓）"
        return match[0]

    return MARKDOWN_LINK.sub(replace, content)


def remove_page_references(data: dict, asset_id: str) -> None:
    pages = []
    for route in rows(data.get("page_lookup")):
        primary = strings(route.get("primary"))
        optional = strings(route.get("optional"))
        if asset_id in primary or asset_id in optional:
            primary = [item for item in primary if item != asset_id]
            optional = [item for item in optional if item != asset_id]
            if not primary and optional:
                primary.append(optional.pop(0))
            if not primary:
                continue
            route = {**route, "primary": primary, "optional": optional}
        pages.append(route)
    data["page_lookup"] = pages


def trash_asset(root: Path, product: str, asset_id: str, expected: str, move_to_trash) -> None:
    folder = product_folder(root, product) if product else None
    if not folder:
        raise LookupError("找不到这一产品的素材目录")
    index = local_file(folder, INDEX)
    if not index:
        raise LookupError("找不到这一产品的素材索引")
    index_before = index.read_bytes()
    data = read_index(folder)
    asset = next((row for row in indexed_assets(data) if row["id"] == asset_id), None)
    image = local_file(folder, asset["path"]) if asset else None
    if not image or image.suffix.lower() not in IMAGE_MEDIA_TYPES:
        raise LookupError("这张素材已移除或文件不存在")
    if asset.get("sha256") != expected or hashlib.sha256(image.read_bytes()).hexdigest() != expected:
        raise ValueError("图片已更新，请刷新后再移除")

    for group in strings(data.get("asset_groups")):
        for row in rows(data.get(group)):
            if row is asset:
                continue
            paths = [text(row.get("path")), *strings(row.get("sources"))]
            if any(local_file(folder, path) == image for path in paths if path) or asset_id in strings(row.get("parents")):
                raise ValueError(f"素材 {row['id']} 仍引用这张图片，请先处理该引用")
    if raw := text(data.get("raw_index")):
        inventory = local_file(folder, raw)
        if inventory:
            for capture in rows(json.loads(inventory.read_text(encoding="utf-8-sig")).get("captures")):
                paths = [text(capture.get(key)) for key in ("heic", "mov", "path")]
                paths.extend(text(file.get("path")) for file in rows(capture.get("files")))
                if any(local_file(folder, path) == image for path in paths if path):
                    raise ValueError("该文件已登记在原片索引中，请从来源素材整理流程移除")

    for group in strings(data.get("asset_groups")):
        data[group] = [row for row in data[group] if row is not asset]
    data.setdefault("trashed_assets", {})[asset_id] = {
        **asset, "trashed_at": datetime.now(timezone.utc).isoformat(),
    }
    remove_page_references(data, asset_id)

    preview = local_file(folder, text(data.get("preview")))
    catalog = local_file(folder, "产品素材清单.md")
    if not preview or not catalog or not preview.is_relative_to(index.parent) or preview == image:
        raise ValueError("素材预览或清单缺失，请先整理产品素材")
    catalog_before = catalog.read_bytes()
    preview_before = preview.stat().st_mtime_ns
    script = Path(__file__).resolve().parents[1] / "scripts" / "build_preview.py"

    with TemporaryDirectory(prefix=".trash-material-", dir=folder) as tmp:
        stage = Path(tmp)
        revised_index = stage / "index.json"
        revised_catalog = stage / "catalog.md"
        revised_preview = stage / ("preview" + preview.suffix)
        staged_index = {**data, "preview": revised_preview.relative_to(folder).as_posix()}
        revised_index.write_text(json.dumps(staged_index, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        subprocess.run([sys.executable, str(script), str(folder), "--index", revised_index.relative_to(folder).as_posix()],
                       check=True, capture_output=True, timeout=30)
        revised_index.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        revised_catalog.write_text(trash_catalog_links(folder, catalog_before.decode("utf-8"), image), encoding="utf-8")

        if (index.read_bytes() != index_before or catalog.read_bytes() != catalog_before
                or preview.stat().st_mtime_ns != preview_before or hashlib.sha256(image.read_bytes()).hexdigest() != expected):
            raise ValueError("图库在操作期间有更新，请刷新后再移除")

        updates = ((index, revised_index), (catalog, revised_catalog), (preview, revised_preview))
        backups = []
        try:
            for number, (target, replacement) in enumerate(updates):
                backup = stage / f"backup-{number}"
                os.link(target, backup)
                shutil.copymode(target, replacement)
                os.replace(replacement, target)
                backups.append((target, backup))
            try:
                move_to_trash(image)
            except OSError:
                if image.exists():
                    raise
            if image.exists():
                raise OSError("图片仍在原位置")
        except (OSError, RuntimeError, ValueError):
            for target, backup in reversed(backups):
                os.replace(backup, target)
            raise
