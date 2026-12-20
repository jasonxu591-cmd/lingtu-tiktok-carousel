#!/usr/bin/env python3
"""Read-only checks for a local product reference library."""

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path, PureWindowsPath
from urllib.parse import unquote, urlsplit


SELECTED_GROUPS = {"product_references", "selected_photos", "comparison_photos"}
GENERATION_MODES = {"生图主参考", "生图辅助参考", "商家图辅助参考"}
READ_ONLY_MODES = {"资料核对", "规格核对", "读数核对", "买家观察"}
CATALOG_SECTIONS = ("从哪开始", "确认与待确认", "按页面选图", "素材分类与来源", "后续可补拍")
PAGE_TABLE_HEADER = "| 页面用途 | 款式或色款 | 首选 | 备选 | 用法 |"


def local_path(root, value, label, allow_directory=False):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{label}: 缺少本地路径")
    if Path(value).is_absolute() or PureWindowsPath(value).drive:
        raise ValueError(f"{label}: 请使用产品目录相对路径，当前为 {value}")
    path = (root / value).resolve()
    if path != root and root not in path.parents:
        raise ValueError(f"{label}: 路径超出产品目录：{value}")
    if not path.is_file() and not (allow_directory and path.is_dir()):
        raise ValueError(f"{label}: 文件或目录不存在：{value}")
    return path


def array(value, label):
    if not isinstance(value, list):
        raise ValueError(f"{label}: 应为 JSON 数组")
    return value


def strings(value, label):
    items = array(value, label)
    if any(not isinstance(item, str) or not item.strip() for item in items):
        raise ValueError(f"{label}: 数组元素应为非空字符串")
    return items


def required_text(record, key, label):
    value = record.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{label}.{key}: 应为非空字符串")


def check_asset_fields(row, key, image, open_image):
    for field in ("view", "use_mode"):
        required_text(row, field, key)
    if "color" not in row or row["color"] is not None:
        required_text(row, "color", key)
    if not strings(row.get("uses"), f"{key}.uses"):
        raise ValueError(f"{key}.uses: 至少登记一个用途")
    for field in ("features", "limitations"):
        if field in row:
            strings(row[field], f"{key}.{field}")
    if "note" in row:
        required_text(row, "note", key)
    if {"width", "height", "size_px", "notes"} & row.keys():
        raise ValueError(f"{key}: 请使用 dimensions 和 note 记录尺寸与备注")
    dimensions = array(row.get("dimensions"), f"{key}.dimensions")
    if len(dimensions) != 2 or any(type(side) is not int or side <= 0 for side in dimensions):
        raise ValueError(f"{key}.dimensions: 应为两个正整数 [宽, 高]")
    with open_image(image) as photo:
        if list(photo.size) != dimensions:
            raise ValueError(f"{key}.dimensions: 登记尺寸 {dimensions} 与实际 {list(photo.size)} 不符")
    digest = row.get("sha256")
    if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise ValueError(f"{key}.sha256: 应为 64 位小写十六进制字符")


def sha256(path):
    result = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            result.update(block)
    return result.hexdigest()


def check_markdown_links(root, index, preview, catalog_text=None):
    catalog = root / "产品素材清单.md"
    if catalog_text is None:
        catalog_text = catalog.read_text(encoding="utf-8")
    lines = catalog_text.splitlines()
    if not lines or lines[0] != f"# {root.name}｜产品素材清单":
        raise ValueError(f"{catalog.name}: 标题应为「{root.name}｜产品素材清单」")
    sections = []
    entry_links = set()
    has_page_table = False
    fence = ""
    for line_no, line in enumerate(lines, 1):
        marker = re.match(r"^ {0,3}(`{3,}|~{3,})(.*)", line)
        if marker and not fence:
            fence = marker[1]
            continue
        if fence:
            if marker and marker[1].startswith(fence) and not marker[2].strip():
                fence = ""
            continue
        heading = re.match(r"^##\s+(.+?)\s*$", line)
        if heading:
            sections.append(heading[1])
        if sections and sections[-1] == "按页面选图" and line.strip() == PAGE_TABLE_HEADER:
            has_page_table = True
        line = re.sub(r"(`+).*?\1", "", line)
        starts = re.finditer(r"\]\(\s*|^ {0,3}\[[^\]]+\]:\s*", line)
        for match in starts:
            tail = line[match.end():]
            if tail.startswith("<"):
                dest = tail[1:].partition(">")[0]
            else:
                # A bare Markdown destination can contain balanced parentheses.
                target = []
                depth = 0
                for char in re.findall(r"\\.|.", tail):
                    if char.isspace() or (char == ")" and depth == 0):
                        break
                    if char == "(":
                        depth += 1
                    elif char == ")":
                        depth -= 1
                    target.append(char.lstrip("\\") if len(char) == 2 else char)
                dest = "".join(target)
            parts = urlsplit(dest)
            if parts.scheme or parts.netloc or not parts.path:
                continue
            target = local_path(root, unquote(parts.path), f"{catalog.name}:{line_no}", True)
            if sections and sections[-1] == CATALOG_SECTIONS[0]:
                entry_links.add(target)
    if tuple(sections) != CATALOG_SECTIONS:
        raise ValueError(f"{catalog.name}: 二级标题应依序为 {' / '.join(CATALOG_SECTIONS)}")
    if not {index, preview} <= entry_links:
        raise ValueError(f"{catalog.name}: 「从哪开始」应链接素材索引和选图预览")
    if not has_page_table:
        raise ValueError(f"{catalog.name}: 「按页面选图」缺少标准表头")


def check(root, index, *, catalog_text=None):
    if not root.is_dir():
        raise ValueError(f"找不到产品目录：{root}")
    root_entries = {"产品素材清单.md", "AI参考图", "来源素材"}
    unexpected = sorted(item.name for item in root.iterdir()
                        if not item.name.startswith(".") and item.name not in root_entries)
    if unexpected:
        raise ValueError(f"产品根目录有未归类的文件或目录：{'、'.join(unexpected)}")
    for name in ("AI参考图", "来源素材"):
        if not (root / name).is_dir():
            raise ValueError(f"产品根目录缺少 {name}/")
    path = local_path(root, index, "--index")
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"{index}: 根节点应为 JSON 对象")
    if type(data.get("schema_version")) is not int or data["schema_version"] != 1:
        raise ValueError("schema_version 应为 1")
    required_text(data, "product", "素材索引")
    if data.get("relative_to_index") != "..":
        raise ValueError("relative_to_index 应为 '..'，素材路径相对于产品目录")
    for field in ("confirmed", "pending"):
        if not isinstance(data.get(field), dict):
            raise ValueError(f"{field} 应为 JSON 对象")
    try:
        from PIL import Image
    except ImportError as error:
        raise ValueError("校验实际像素尺寸需要 Pillow，请使用带 Pillow 的 Python") from error
    group_names = strings(data.get("asset_groups"), "asset_groups")
    if not group_names or len(set(group_names)) != len(group_names):
        raise ValueError("asset_groups 应列出唯一的素材数组名称")
    gallery = path.parent
    preview_groups = strings(data.get("preview_groups"), "preview_groups")
    if not preview_groups or len(set(preview_groups)) != len(preview_groups) or set(preview_groups) - set(group_names):
        raise ValueError("preview_groups 应列出 asset_groups 中已有且不重复的分组")
    preview = local_path(root, data.get("preview"), "preview")
    with Image.open(preview) as preview_image:
        preview_image.verify()
    preview_digest = sha256(preview)
    tools_only = {preview}
    if data.get("raw_index") is not None:
        tools_only.add(local_path(root, data["raw_index"], "raw_index"))
    ids = {}
    excluded = set()
    images = {}
    selected = set()
    historical = set()
    replaced = {}
    for group in group_names:
        for pos, row in enumerate(array(data.get(group), group)):
            if not isinstance(row, dict):
                raise ValueError(f"{group}[{pos}]: 素材条目应为 JSON 对象")
            key = row.get("id")
            if not isinstance(key, str) or not key.strip():
                raise ValueError(f"{group}[{pos}]: 缺少有效的素材 id")
            if key in ids:
                raise ValueError(f"{group}[{pos}]: 素材 id 重复：{key}")
            ids[key] = row
            image = local_path(root, row.get("path"), key)
            images[key] = image
            check_asset_fields(row, key, image, Image.open)
            mode = row["use_mode"]
            archived = row.get("status") in ("archived", "superseded", "已归档", "已替换")
            if archived or mode in ("archive_only", "仅归档"):
                historical.add(key)
            inactive = key in historical or mode in ("仅预览", "选图预览")
            if inactive or image in tools_only:
                excluded.add(key)
                if mode in GENERATION_MODES:
                    raise ValueError(f"{key}: 归档或预览素材被标记为生图参考")
            featured = group in SELECTED_GROUPS or group in preview_groups
            if not inactive and (mode in GENERATION_MODES or (featured and mode not in READ_ONLY_MODES)):
                if gallery not in image.parents or image in tools_only or image == path:
                    raise ValueError(f"{key}: 精选素材须指向图库内的独立图片：{row['path']}")
                if image.suffix.lower() not in (".jpg", ".jpeg", ".png", ".webp"):
                    raise ValueError(f"{key}: 精选图片应为 JPEG、PNG 或 WebP：{row['path']}")
                selected.add(key)
            revision = row.get("local_revision")
            if isinstance(revision, dict) and "replaced_sha256" in revision:
                field = f"{key}.local_revision.replaced_sha256"
                for digest in strings(revision["replaced_sha256"], field):
                    if not re.fullmatch("[0-9a-fA-F]{64}", digest):
                        raise ValueError(f"{field}: 无效的 SHA-256：{digest}")
                    replaced[digest.lower()] = key
            for src in strings(row.get("sources"), f"{key}.sources"):
                local_path(root, src, f"{key}.sources")
    trashed = data.get("trashed_assets", {})
    if not isinstance(trashed, dict) or trashed.keys() & ids.keys():
        raise ValueError("已移除素材的编号不能与现有素材重复")
    if not selected and not trashed:
        raise ValueError("缺少可单独使用的精选参考图")
    hashes = {}
    selected_hashes = {}
    for key, row in ids.items():
        image = images[key]
        if image not in hashes:
            hashes[image] = sha256(image)
        actual = hashes[image]
        if key not in historical and actual in replaced:
            raise ValueError(f"{key}: {row['path']} 命中 {replaced[actual]} 已停用的旧图指纹")
        if actual != row["sha256"]:
            raise ValueError(f"{key}: 文件内容与 sha256 不符：{row['path']}")
        if key in selected:
            if actual == preview_digest:
                raise ValueError(f"{key}: 精选图片与选图预览内容相同：{row['path']}")
            if actual in selected_hashes:
                raise ValueError(f"{key}: 与 {selected_hashes[actual]} 的精选图片相同，请复用已有编号")
            selected_hashes[actual] = key
        for parent in strings(row.get("parents", []), f"{key}.parents"):
            if parent not in ids or parent == key:
                raise ValueError(f"{key}.parents: 无效的来源编号 {parent}")
    routes = array(data.get("page_lookup"), "page_lookup")
    for pos, route in enumerate(routes):
        if not isinstance(route, dict):
            raise ValueError(f"page_lookup[{pos}]: 应为 JSON 对象")
        label = f"page_lookup[{pos}] ({route.get('page', '')})"
        for field in ("page", "color"):
            required_text(route, field, label)
        for field in ("primary", "optional"):
            values = strings(route.get(field), f"{label}.{field}")
            if field == "primary" and not values:
                raise ValueError(f"{label}.primary: 至少登记一个首选编号")
            for key in values:
                if key not in ids or key in excluded:
                    raise ValueError(f"{label}.{field}: {key} 未登记或已排除出选图范围")
    check_markdown_links(root, path, preview, catalog_text)
    return len(ids), len(routes)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("product_dir", metavar="PRODUCT_DIR", type=Path)
    parser.add_argument("--index", default="AI参考图/素材索引.json", metavar="RELATIVE")
    args = parser.parse_args()
    try:
        assets, routes = check(args.product_dir.expanduser().resolve(), args.index)
    except (OSError, ValueError, RuntimeError) as error:
        print(f"校验失败：{error}", file=sys.stderr)
        return 1
    print(f"校验通过：{assets} 个素材编号，{routes} 条页面选图记录。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
