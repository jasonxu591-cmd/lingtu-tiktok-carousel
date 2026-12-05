#!/usr/bin/env python3
"""压缩本批刚归档的独立照片，保留名称和格式。"""

import argparse
import os
from pathlib import Path
import shutil
import subprocess
import tempfile


MAX_BYTES = 2 * 1024**2
MAX_EDGE = 2048
JPEG_QUALITY = 86
FORMATS = {".jpg": "jpeg", ".jpeg": "jpeg", ".heic": "heic", ".webp": "webp"}


def intake_path(root, name):
    path = root / name
    if name.is_absolute() or any(part.startswith(".") for part in name.parts):
        raise ValueError("请使用产品目录内的相对文件路径")
    if path.resolve() != path or not path.is_file():
        raise ValueError("只接收本批新归档的普通文件路径")
    return path


def paired_with_mov(path):
    return any(
        sibling.suffix.lower() == ".mov"
        and sibling.stem.casefold() == path.stem.casefold()
        and sibling.is_file()
        for sibling in path.parent.iterdir()
    )


def sips(*args):
    result = subprocess.run(["sips", *args], capture_output=True, text=True)
    if result.returncode:
        raise ValueError(result.stderr.strip() or "sips 处理失败")
    return result.stdout


def sips_info(path):
    keys = ("format", "pixelWidth", "pixelHeight", "orientation", "profile", "hasAlpha")
    args = [argument for key in keys for argument in ("-g", key)]
    fields = dict(line.strip().split(": ", 1) for line in sips(*args, path).splitlines()
                  if line.startswith("  ") and ": " in line)
    if any(key not in fields for key in keys) or not all(
        fields[key].isdigit() for key in ("pixelWidth", "pixelHeight")
    ):
        raise ValueError("无法读取完整图像信息")
    size = (int(fields["pixelWidth"]), int(fields["pixelHeight"]))
    orientation = fields["orientation"] if fields["orientation"].isdigit() else "1"
    return fields["format"], size, orientation, fields["profile"], fields["hasAlpha"]


def encode_sips(source, output, expected_format):
    fmt, size, orientation, profile, alpha = sips_info(source)
    if fmt != expected_format:
        raise ValueError("实际格式与文件扩展名不符，或该文件不是单张照片")
    args = ["-Z", str(MAX_EDGE)] if max(size) > MAX_EDGE else []
    if fmt == "jpeg":
        args += ["-s", "formatOptions", str(JPEG_QUALITY)]
    elif not args:
        # Force encoding for a large HEIC that is already within the pixel cap.
        args += ["-s", "format", "heic"]
    sips(*args, source, "--out", output)
    new_format, new_size, new_orientation, new_profile, new_alpha = sips_info(output)
    if (new_format, new_orientation, new_alpha) != (fmt, orientation, alpha):
        raise ValueError("压缩后格式、方向或透明通道发生变化")
    if profile != "<nil>" and new_profile != profile:
        raise ValueError("压缩后色彩配置发生变化")
    return size, new_size


def encode_webp(source, output):
    try:
        from PIL import Image
    except ImportError as error:
        raise ValueError("静态 WebP 压缩需要带 Pillow 的 Python") from error

    with Image.open(source) as image:
        if image.format != "WEBP":
            raise ValueError("实际格式与 WebP 扩展名不符")
        if image.is_animated:
            return None
        size = image.size
        metadata = {key: image.info[key] for key in ("icc_profile", "exif", "xmp")
                    if image.info.get(key)}
        image.thumbnail((MAX_EDGE, MAX_EDGE), Image.Resampling.LANCZOS)
        image.save(output, format="WEBP", quality=JPEG_QUALITY, **metadata)
    with Image.open(output) as image:
        image.load()
        if image.format != "WEBP" or any(image.info.get(key) != value for key, value in metadata.items()):
            raise ValueError("压缩后 WebP 格式或元数据发生变化")
        return size, image.size


def signature(path):
    info = path.stat()
    return info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def compress(path):
    original = signature(path)
    original_bytes = original[1]
    fmt = FORMATS.get(path.suffix.lower())
    if not fmt or original_bytes <= MAX_BYTES or paired_with_mov(path):
        return "保留原件"

    with tempfile.TemporaryDirectory(dir=path.parent, prefix=".intake-") as tmp:
        output = Path(tmp) / path.name
        dimensions = encode_webp(path, output) if fmt == "webp" else encode_sips(path, output, fmt)
        if dimensions is None:
            return "保留动画 WebP"
        size, new_size = dimensions
        if max(new_size) != min(MAX_EDGE, max(size)):
            raise ValueError("压缩后长边不合预期")
        if abs(new_size[0] * size[1] - new_size[1] * size[0]) > max(size):
            raise ValueError("压缩后画幅比例不合预期")
        new_bytes = output.stat().st_size
        if new_bytes >= original_bytes:
            raise ValueError("压缩结果没有变小")
        shutil.copystat(path, output)
        if path.is_symlink() or signature(path) != original or paired_with_mov(path):
            raise ValueError("文件或实况配对在处理期间发生变化")
        os.replace(output, path)
    return f"压缩完成 {new_size[0]}×{new_size[1]}，{original_bytes} → {new_bytes} 字节"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("product_dir", type=Path, metavar="PRODUCT_DIR")
    parser.add_argument("photos", nargs="+", type=Path, metavar="RELATIVE_PHOTO")
    args = parser.parse_args()
    root = args.product_dir.expanduser().resolve()
    if not root.is_dir():
        parser.error("产品目录不存在")
    failed = False
    for name in dict.fromkeys(args.photos):
        try:
            result = compress(intake_path(root, name))
        except (OSError, ValueError) as error:
            failed = True
            result = f"文件未替换（{error}）"
        print(f"{name}\t{result}")
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
