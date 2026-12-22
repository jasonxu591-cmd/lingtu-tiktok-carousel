"""Split a local grid and register the chosen cells for planning."""

from contextlib import closing
from datetime import datetime
import errno
from functools import lru_cache
import hashlib
import io
import json
import logging
import os
from pathlib import Path
import re
import sqlite3
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from PIL import Image, ImageDraw, ImageFont, ImageOps, UnidentifiedImageError

if __package__:
    from . import track
else:
    import track


GRID_ID = re.compile(r"[0-9a-f]{32}")
COVER_CODE = re.compile(r"FM-([0-9]{6,18})", re.IGNORECASE)
CELLS = tuple(range(1, 17))
MAX_UPLOAD_BYTES = 25 * 1024 * 1024
MAX_PIXELS = 32_000_000
MAX_CAPTION_LENGTH = 32


class GridConflict(ValueError):
    pass


def save_request(root, grid_id, product, idea, origin):
    grid_directory(root, grid_id)
    materials = root / "产品素材"
    folder = materials / product
    if (not product.strip() or product in (".", "..") or "/" in product or "\\" in product
            or folder.is_symlink() or not folder.is_dir()):
        raise ValueError("在本项目的产品素材目录中找不到该产品")
    record = {"gridId": grid_id, "product": product, "idea": idea, "origin": origin}
    with track.locked_directory(root) as directory:
        requests = directory.parent / "cover-requests"
        path = requests / f"{grid_id}.json"
        if requests.is_symlink() or path.is_symlink():
            raise GridConflict("封面任务文件暂时无法保存")
        requests.mkdir(mode=0o700, exist_ok=True)
        if path.exists():
            if json.loads(path.read_text(encoding="utf-8")) != record:
                raise GridConflict("该封面任务已保存其他内容")
        else:
            track.save(path, record)
    return path.relative_to(root).as_posix()


def grid_directory(root, grid_id):
    if not GRID_ID.fullmatch(grid_id):
        raise FileNotFoundError("没有找到这组封面")
    parent = root / ".dashboard" / "cover-grids"
    folder = parent / grid_id
    if parent.parent.is_symlink() or parent.is_symlink() or folder.is_symlink():
        raise FileNotFoundError("没有找到这组封面")
    return folder


def cell_image(root, grid_id, cell):
    folder = grid_directory(root, grid_id)
    if cell not in CELLS:
        raise FileNotFoundError("没有找到这张封面")
    image = folder / f"{cell:02d}.jpg"
    if image.is_symlink() or not image.is_file():
        raise FileNotFoundError("没有找到这张封面")
    return image


def cell_preview(root, grid_id, cell):
    original = cell_image(root, grid_id, cell)
    preview = original.parent / "captioned" / original.name
    if preview.parent.is_symlink() or preview.is_symlink() or not preview.is_file():
        return original
    return preview


def grid_captions(folder):
    path = folder / "captions.json"
    if path.is_symlink() or not path.is_file():
        return {}
    captions = normalize_captions(json.loads(path.read_text(encoding="utf-8")))
    return {cell: item["text"] if isinstance(item, dict) else item for cell, item in zip(CELLS, captions)}


def require_grid(root, grid_id):
    for cell in CELLS:
        cell_image(root, grid_id, cell)


def open_catalog(root):
    path = root / ".dashboard" / "cover-catalog.sqlite"
    if path.parent.is_symlink() or path.is_symlink():
        raise OSError("封面编号库暂时无法读取")
    conn = sqlite3.connect(path, timeout=10)
    try:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS covers (
                number INTEGER PRIMARY KEY AUTOINCREMENT,
                grid_id TEXT NOT NULL,
                cell INTEGER NOT NULL,
                UNIQUE (grid_id, cell)
            )
        """)
    except sqlite3.Error:
        conn.close()
        raise
    return conn


def cover_codes(root, grid_id):
    if not grid_directory(root, grid_id).is_dir():
        raise FileNotFoundError("没有找到这组封面")
    with closing(open_catalog(root)) as conn:
        def read_codes():
            return {cell: f"FM-{number:06d}" for cell, number in
                    conn.execute("SELECT cell, number FROM covers WHERE grid_id = ?", (grid_id,))}

        codes = read_codes()
        if len(codes) != len(CELLS):
            with conn:
                conn.execute("BEGIN IMMEDIATE")
                existing = read_codes()
                if len(existing) != len(CELLS):
                    require_grid(root, grid_id)
                conn.executemany("INSERT INTO covers (grid_id, cell) VALUES (?, ?)",
                                 ((grid_id, cell) for cell in CELLS if cell not in existing))
                codes = read_codes()
        return codes


def available_codes(root, grid_id, codes):
    available = {}
    for cell, code in codes.items():
        try:
            cell_image(root, grid_id, cell)
        except FileNotFoundError:
            continue
        available[cell] = code
    return available


def entered_cells(batch):
    cells = {}
    for entry in batch.get("series") or []:
        planning = entry.get("planningInput") if isinstance(entry, dict) else None
        cell = planning.get("cell") if isinstance(planning, dict) else None
        if type(cell) is int and cell in CELLS and not entry.get("discardedAt"):
            cells[cell] = entry
    return cells


def read_batch(path):
    if path.is_symlink():
        raise GridConflict("批次记录暂时无法读取")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except json.JSONDecodeError as error:
        raise GridConflict("批次记录暂时无法读取") from error
    if not isinstance(data, dict) or not isinstance(data.get("series"), list):
        raise GridConflict("批次记录格式不完整")
    return data


def candidate_codes(root, grid_id, codes):
    batch = root / ".dashboard" / "batches" / f"cover-{grid_id}.json"
    entered = entered_cells(read_batch(batch) or {})
    return {cell: code for cell, code in codes.items() if cell not in entered}


def _json_object(path):
    if path.is_symlink() or not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def grid_generated_at(folder, request_path):
    original = folder / "original"
    if original.is_file() and not original.is_symlink():
        stamp = original.stat().st_mtime
    else:
        stamps = [path.stat().st_mtime for cell in CELLS
                  if (path := folder / f"{cell:02d}.jpg").is_file() and not path.is_symlink()]
        if stamps:
            stamp = max(stamps)
        elif request_path.is_file() and not request_path.is_symlink():
            stamp = request_path.stat().st_mtime
        else:
            stamp = folder.stat().st_mtime
    return datetime.fromtimestamp(stamp, ZoneInfo("Asia/Shanghai")).isoformat()


def pending_groups(root):
    parent = root / ".dashboard" / "cover-grids"
    if parent.parent.is_symlink() or parent.is_symlink() or not parent.is_dir():
        return []
    groups = []
    for folder in sorted(parent.iterdir(), key=lambda item: item.name):
        grid_id = folder.name
        if not GRID_ID.fullmatch(grid_id) or folder.is_symlink() or not folder.is_dir():
            continue
        request_path = root / ".dashboard" / "cover-requests" / f"{grid_id}.json"
        request = _json_object(request_path)
        batch_path = root / ".dashboard" / "batches" / f"cover-{grid_id}.json"
        batch = _json_object(batch_path)
        if request is None and batch is None:
            continue
        try:
            codes = available_codes(root, grid_id, cover_codes(root, grid_id))
            candidates = candidate_codes(root, grid_id, codes)
        except (FileNotFoundError, OSError, sqlite3.Error, json.JSONDecodeError, GridConflict):
            continue
        if not candidates:
            continue
        product = request.get("product") if request and isinstance(request.get("product"), str) else ""
        idea = request.get("idea") if request and isinstance(request.get("idea"), str) else ""
        if batch and isinstance(batch.get("product"), str):
            product = batch["product"]
        if batch and not idea:
            for entry in batch.get("series") or []:
                planning = entry.get("planningInput") if isinstance(entry, dict) else None
                if isinstance(planning, dict) and isinstance(planning.get("idea"), str):
                    idea = planning["idea"]
                    break
        groups.append({"id": grid_id, "product": product, "idea": idea,
                       "createdAt": grid_generated_at(folder, request_path)})
    return groups


def trash_cells(root, grid_id, cells, move_to_trash):
    with track.locked_directory(root) as directory:
        codes = cover_codes(root, grid_id)
        batch = directory / f"cover-{grid_id}.json"
        entered = entered_cells(read_batch(batch) or {})
        if any(cell in entered for cell in cells):
            raise GridConflict("已进入策划的封面请到任务中心处理")
        if any(cell not in codes for cell in cells):
            raise ValueError("请选择有效的候选封面")
        folder = grid_directory(root, grid_id)
        paths = {cell: folder / f"{cell:02d}.jpg" for cell in dict.fromkeys(cells)}
        existing = [cell_image(root, grid_id, cell) for cell, path in paths.items()
                    if path.exists() or path.is_symlink()]
        try:
            if existing:
                move_to_trash(existing)
        except OSError:
            # The system may have moved some items before reporting a failure.
            logging.getLogger("uvicorn.error").warning("部分候选封面可能未移到废纸篓", exc_info=True)
        return [cell for cell, path in paths.items() if not path.exists()]


def backfill_catalog(root):
    parent = grid_directory(root, "0" * 32).parent
    if not parent.is_dir():
        return
    for folder in sorted(parent.iterdir()):
        if GRID_ID.fullmatch(folder.name):
            try:
                cover_codes(root, folder.name)
            except FileNotFoundError:
                continue


def cover_by_code(root, code):
    match = COVER_CODE.fullmatch(code)
    if not match:
        raise FileNotFoundError("没有找到这个编号")
    number = int(match.group(1))
    with closing(open_catalog(root)) as conn:
        row = conn.execute("SELECT grid_id, cell FROM covers WHERE number = ?", (number,)).fetchone()
    if row is None:
        raise FileNotFoundError("没有找到这个编号")
    grid_id, cell = row
    path = cell_image(root, grid_id, cell)
    caption = grid_captions(path.parent).get(cell)
    return {"code": f"FM-{number:06d}", "gridId": grid_id, "cell": cell,
            "reference": path.relative_to(root).as_posix(), "imageUrl": f"/api/cover-planning/{grid_id}/cells/{cell}",
            **({"caption": caption} if caption else {})}


def normalize_captions(captions):
    if not isinstance(captions, list) or len(captions) != len(CELLS):
        raise ValueError("请按切片顺序提供 16 条文案")
    normalized = []
    for cell, item in zip(CELLS, captions):
        text = item.get("text") if isinstance(item, dict) else item
        if (not isinstance(text, str) or not text.strip() or len(text.strip()) > MAX_CAPTION_LENGTH
                or not text.strip().isprintable()):
            raise ValueError(f"第 {cell:02d} 格文案应为 1 至 {MAX_CAPTION_LENGTH} 字")
        if isinstance(item, dict):
            box = item.get("box")
            if (not isinstance(box, list) or len(box) != 4
                    or not all(type(value) in (int, float) and 0 <= value <= 1 for value in box)
                    or box[2] <= 0 or box[3] <= 0 or box[0] + box[2] > 1 or box[1] + box[3] > 1):
                raise ValueError(f"第 {cell:02d} 格的文案框须在切片范围内")
            normalized.append({"text": text.strip(), "box": box})
        else:
            normalized.append(text.strip())
    return normalized


@lru_cache(maxsize=1)
def caption_font():
    windows_fonts = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
    for path, index in (
        ("/System/Library/Fonts/Hiragino Sans GB.ttc", 2),
        ("/System/Library/Fonts/PingFang.ttc", 11),
        ("/System/Library/Fonts/STHeiti Medium.ttc", 0),
        (windows_fonts / "msyhbd.ttc", 0),
        (windows_fonts / "msyh.ttc", 0),
        ("/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc", 2),
        ("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc", 2),
    ):
        try:
            return ImageFont.truetype(path, 16, index=index)
        except OSError:
            continue
    raise OSError("本机缺少支持中文的字体，无法写入封面文案")


def write_caption(image, caption, box=None):
    width, height = image.size
    safe_left = (width + 9) // 10
    safe_top = (height + 9) // 10
    safe_right = width - safe_left - 1
    safe_bottom = height - safe_top - 1
    size = max(1, min(round(width * .073), round(height * .08)))
    font = caption_font().font_variant(size=size)
    draw = ImageDraw.Draw(image, "RGBA")

    caption_left, caption_top = safe_left, safe_top
    caption_right, caption_bottom = safe_right, safe_bottom
    if box is not None:
        x, y, area_width, area_height = box
        caption_left = max(safe_left, round(x * width))
        caption_top = max(safe_top, round(y * height))
        caption_right = min(safe_right, round((x + area_width) * width))
        caption_bottom = min(safe_bottom, round((y + area_height) * height))
    horizontal_padding = max(2, round(size * .30))
    vertical_padding = max(2, round(size * .20))
    text_width = caption_right - caption_left - 2 * horizontal_padding
    lines = [""]
    for char in caption:
        if lines[-1] and draw.textlength(lines[-1] + char, font=font) > text_width:
            lines.append("")
        lines[-1] += char
    text = "\n".join(lines)
    spacing = max(2, round(size * .2))
    left, top, right, bottom = draw.multiline_textbbox((0, 0), text, font=font, spacing=spacing)
    panel_right = caption_left + right - left + 2 * horizontal_padding
    panel_bottom = caption_top + bottom - top + 2 * vertical_padding
    if panel_right > caption_right or panel_bottom > caption_bottom:
        raise ValueError("文案排不进四边各留 10% 的安全区，请调整位置或缩短钩子")
    draw.rounded_rectangle((caption_left, caption_top, panel_right, panel_bottom),
                           radius=vertical_padding + 1, fill=(255, 251, 245, 238))
    draw.multiline_text((caption_left + horizontal_padding - left, caption_top + vertical_padding - top),
                        text, font=font, fill=(34, 31, 28), spacing=spacing)


def write_grid_slices(content, destination, captions):
    try:
        with Image.open(io.BytesIO(content), formats=["JPEG", "PNG", "WEBP"]) as original:
            if original.width * original.height > MAX_PIXELS:
                raise ValueError("合集尺寸过大，请缩小图片后再上传")
            if getattr(original, "is_animated", False):
                raise ValueError("请上传静态 JPG、PNG 或 WebP 图片")
            corrected = ImageOps.exif_transpose(original)
            if corrected.has_transparency_data:
                layer = corrected.convert("RGBA")
                picture = Image.new("RGB", layer.size, "white")
                picture.paste(layer, mask=layer.getchannel("A"))
            else:
                picture = corrected.convert("RGB")
    except (OSError, UnidentifiedImageError, Image.DecompressionBombError) as error:
        raise ValueError("无法读取合集，请上传完整的 JPG、PNG 或 WebP 图片") from error
    width, height = picture.size
    if min(width, height) < 4:
        raise ValueError("合集尺寸不足以切出 4×4 张封面")
    if captions:
        previews = destination / "captioned"
        previews.mkdir()
    for cell in CELLS:
        row, column = divmod(cell - 1, 4)
        box = (column * width // 4, row * height // 4,
               (column + 1) * width // 4, (row + 1) * height // 4)
        image = picture.crop(box)
        filename = f"{cell:02d}.jpg"
        image.save(destination / filename, quality=92)
        if captions:
            item = captions[cell - 1]
            try:
                if isinstance(item, dict):
                    write_caption(image, item["text"], item["box"])
                else:
                    write_caption(image, item)
            except ValueError as error:
                raise ValueError(f"第 {cell:02d} 格：{error}") from error
            image.save(previews / filename, quality=92)


def save_grid(root, grid_id, content, captions=None):
    folder = grid_directory(root, grid_id)
    digest = hashlib.sha256(content).hexdigest()
    captions = normalize_captions(captions) if captions is not None else None
    caption_data = json.dumps(captions, ensure_ascii=False) if captions else None

    def check_existing():
        marker = folder / "sha256"
        caption_file = folder / "captions.json"
        if (marker.is_symlink() or not marker.is_file() or marker.read_text(encoding="ascii") != digest
                or caption_file.is_symlink()
                or (caption_file.read_text(encoding="utf-8") if caption_file.exists() else None) != caption_data):
            raise GridConflict("这组策划已有封面图，请新建一组后再上传")

    if folder.exists():
        check_existing()
        return cover_codes(root, grid_id)
    folder.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".grid-", dir=folder.parent) as temporary:
        staged = Path(temporary) / "grid"
        staged.mkdir()
        write_grid_slices(content, staged, captions)
        (staged / "original").write_bytes(content)
        (staged / "sha256").write_text(digest, encoding="ascii")
        if caption_data is not None:
            (staged / "captions.json").write_text(caption_data, encoding="utf-8")
        try:
            staged.rename(folder)
        except OSError as error:
            if error.errno not in (errno.EEXIST, errno.ENOTEMPTY):
                raise
            check_existing()
    return cover_codes(root, grid_id)


def register_batch(root, grid_id, product, idea, cells, *, claim=False):
    batch_id, added, _ = _register_cells(root, grid_id, product, idea, cells, claim=claim)
    return batch_id, added


def _register_cells(root, grid_id, product, idea, cells, *, claim):
    chosen = sorted(cells)
    if not chosen or len(chosen) != len(set(chosen)) or any(cell not in CELLS for cell in chosen):
        raise ValueError("请选择 1 至 16 张不同的封面")

    codes = cover_codes(root, grid_id)
    captions = grid_captions(grid_directory(root, grid_id))
    batch_id = f"cover-{grid_id}"

    def entry_for(cell, used_ids):
        # Keep the FM number, but never reuse a discarded task's draft or job directory.
        series_id = f"s{cell:02d}"
        attempt = 1
        while series_id in used_ids:
            attempt += 1
            series_id = f"s{cell:02d}-r{attempt}"
        work_id = f"{batch_id}-{series_id}"
        return {
            **({"planningStarted": True} if claim else {}),
            "id": series_id,
            "name": codes[cell],
            "job": f".work/v2-production/works/{work_id}",
            "coverJob": f".work/v2-production/jobs/covers/{work_id}/c001",
            "planningInput": {
                "gridId": grid_id, "cell": cell, "code": codes[cell], "idea": idea,
                "reference": f".dashboard/cover-grids/{grid_id}/{cell:02d}.jpg",
                **({"caption": captions[cell]} if cell in captions else {}),
            },
        }

    with track.locked_directory(root) as directory:
        for cell in chosen:
            cell_image(root, grid_id, cell)
        path = directory / f"{batch_id}.json"
        existing = read_batch(path)
        history = existing["series"] if existing else []
        present = entered_cells(existing or {})
        used_ids = {entry["id"] for entry in history}
        added = [entry_for(cell, used_ids) for cell in chosen if cell not in present]
        if existing and any(not entry.get("discardedAt") for entry in history):
            if existing.get("product") != product:
                raise GridConflict("这组封面已按其他产品进入策划，请到任务中心查看")
            pending = [present[cell] for cell in chosen if claim and cell in present
                       and not present[cell].get("planningStarted") and not present[cell].get("draft")]
            for entry in pending:
                track.mark_planning(entry)
            if added or pending:
                history.extend(added)
                existing["target"] = sum(not item.get("discardedAt") for item in history)
                track.save(path, existing)
        else:
            # A fully retired group can be planned again with today's output directory.
            for entry in history:
                entry.setdefault("product", existing["product"])
                entry.setdefault("outputDir", existing["outputDir"])
            day = datetime.now(ZoneInfo("Asia/Shanghai")).date().isoformat()
            args = SimpleNamespace(product=product, target=len(added), source=f"灵感创作 / {grid_id}",
                                   output_dir=f"交付内容/{product}/{day}")
            track.start(root, path, args, None, series=history + added)
        active = {**present, **entered_cells({"series": added})}
        return batch_id, len(added), [active[cell]["id"] for cell in cells]


def claim_covers(root, request):
    """Claim one copied group under the same batch lock used for registration."""
    if not isinstance(request, dict):
        raise ValueError("请提供一组封面资料")
    grid_id, product, idea, codes = (request.get(key) for key in ("gridId", "product", "idea", "codes"))
    if (not isinstance(grid_id, str) or not GRID_ID.fullmatch(grid_id)
            or not isinstance(product, str) or not isinstance(idea, str)
            or not isinstance(codes, list) or not 1 <= len(codes) <= len(CELLS)
            or not all(isinstance(code, str) for code in codes)):
        raise ValueError("请核对合集、产品、想法与封面编号")
    cells = []
    for code in codes:
        cover = cover_by_code(root, code)
        if cover["gridId"] != grid_id:
            raise GridConflict(f"{code} 不属于指定合集")
        cells.append(cover["cell"])
    batch_id, added, series = _register_cells(root, grid_id, product, idea.strip(), cells, claim=True)
    return {"batch": batch_id, "series": series, "added": added}


def claim_cover_input(root, text):
    def claim_group(request):
        return json.dumps(claim_covers(root, request), ensure_ascii=False)

    return track.claim_input(text, claim_group)


if __name__ == "__main__":
    import argparse
    import sys

    parser = argparse.ArgumentParser(description="从标准输入接手灵感创作封面，每行一组 JSON")
    parser.add_argument("--claim", action="store_true", required=True)
    parser.parse_args()
    try:
        sys.exit(claim_cover_input(track.PROJECT_ROOT, sys.stdin.read()))
    except (ValueError, OSError, sqlite3.Error) as error:
        sys.exit(str(error))
