#!/usr/bin/env python3
"""将生成样片归档到商品目录，校验后更新清单。"""
import argparse
from contextlib import closing
from pathlib import Path
import re
import shutil
import sqlite3
import tempfile

from PIL import Image

import check_library
from inventory import SAMPLE_DIR
from product_intake import CATALOG, INDEX, WORK, local, write

HEADING = "### 生成样片（非实拍）"
EXTENSIONS = {"JPEG": ".jpg", "PNG": ".png", "WEBP": ".webp"}


def add_entry(text, label, note, relative):
    for value in (label, note):
        if not value.strip() or len(value.splitlines()) != 1 or any(c in value for c in "[]\r\n"):
            raise ValueError("样片名称和说明须为不含方括号的单行文字")
    entry = f"- [{label}]({relative}) {note}"
    start = text.index("\n## 素材分类与来源\n")
    end = text.index("\n## 后续可补拍\n", start)
    section = text[start:end]
    if entry in section.splitlines():
        return text
    if f"- [{label}](" in section:
        raise ValueError("样片名称已登记，请核对原记录或为新版添加版本号")
    if HEADING in section.splitlines():
        pos = text.index(HEADING, start, end) + len(HEADING)
        following = re.search(r"^#{2,3} ", text[pos:end], re.M)
        if following:
            end = pos + following.start()
        return text[:end].rstrip() + "\n" + entry + "\n\n" + text[end:].lstrip("\n")
    return text[:end].rstrip() + "\n\n" + HEADING + "\n\n" + entry + "\n\n" + text[end:].lstrip("\n")


def archive(root, source, label, note):
    root = root.resolve(strict=True)
    catalog = local(root, CATALOG)
    work = local(root, WORK)
    work.mkdir(exist_ok=True)
    with closing(sqlite3.connect(local(work, "lock.db"), timeout=10)) as lock:
        lock.execute("BEGIN IMMEDIATE")
        before = catalog.read_bytes()
        with tempfile.TemporaryDirectory(dir=work) as tmp:
            staged = Path(tmp) / "sample"
            shutil.copyfile(source, staged)
            with Image.open(staged, formats=list(EXTENSIONS)) as photo:
                ext = EXTENSIONS[photo.format]
                photo.load()
            digest = check_library.sha256(staged)
            relative = (SAMPLE_DIR / (digest + ext)).as_posix()
            target = local(root, relative)
            updated = add_entry(before.decode("utf-8"), label, note, relative)
            target.parent.mkdir(parents=True, exist_ok=True)
            created = not target.exists()
            if created:
                staged.replace(target)
            try:
                if check_library.sha256(target) != digest:
                    raise ValueError("归档文件指纹与样片不符")
                check_library.check(root, INDEX, catalog_text=updated)
                if catalog.read_bytes() != before:
                    raise ValueError("清单已被其他任务修改，请重新归档")
                if updated.encode("utf-8") != before:
                    write(catalog, updated)
            except BaseException:
                if created:
                    target.unlink()
                raise
    return relative


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("product", type=Path)
    parser.add_argument("source", type=Path)
    parser.add_argument("--label", required=True)
    parser.add_argument("--note", required=True)
    args = parser.parse_args()
    try:
        print("已归档并校验", archive(args.product, args.source, args.label, args.note))
    except (ValueError, OSError, RuntimeError, sqlite3.Error) as exc:
        parser.exit(1, f"样片未归档：{exc}\n")


if __name__ == "__main__":
    main()
