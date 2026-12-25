"""Resolve selected merchant originals and private supplements for a hall cover."""
import argparse
import hashlib
import json
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from fastapi import HTTPException

from cli_status import checked_cli, cli_data
from creator_tasks import call
from product_library import local_file, product_folder, read_index
from site_config import SITE, TASK_DB


def resolve(root, product, merchant, mine):
    folder = product_folder(root, product)
    if not folder or not (merchant or mine):
        raise ValueError("请指定广场商品和参考图")
    index = read_index(folder)
    binding = index.get("merchant_import")
    db = sqlite3.connect((root / ".dashboard" / TASK_DB).as_uri() + "?mode=ro", uri=True)
    try:
        task = db.execute("SELECT remote, account FROM tasks WHERE binding=? AND product=?",
                          (binding, product)).fetchone()
    finally:
        db.close()
    if not task:
        raise ValueError("当前站点没有对应的广场任务，请核对商品绑定")
    remote, account = task
    refs = {a["id"]: a for a in index.get("product_references", [])}
    selected = {}
    for code in merchant:
        asset = refs.get(code)
        path = local_file(folder, asset["path"]) if asset else None
        if not path or hashlib.sha256(path.read_bytes()).hexdigest() != asset["sha256"]:
            raise ValueError("商家参考图缺失或已改动，请同步原图")
        selected.setdefault(asset["sha256"], code)
    if not selected:
        detail = call("product", remote)
        if (detail.get("accountId"), detail.get("binding")) != (account, binding) or not detail.get("suggestedCount"):
            raise ValueError("请刷新创作人账号、商品资料和可投数量")
    images = []

    def add(ref, **metadata):
        if not (str(ref.get("url", "")).startswith("https://") and ref.get("expiresIn") == 3600
                and datetime.fromisoformat(ref["expiresAt"].replace("Z", "+00:00")) > datetime.now(timezone.utc)):
            raise ValueError("未获得有效参考链接，请核对授权和 CLI 版本")
        images.append(dict(metadata, url=ref["url"], expiresAt=ref["expiresAt"]))

    for digest, code in selected.items():
        ref = call("product", remote, "--account-id", str(account), "--binding", binding,
                   "--reference-sha256", digest)
        add(ref, source="merchant", productId=remote, id=code, sha256=digest)
    if mine:
        command = ("inspiration", "products", "images", "reference-url")
        _, cli = checked_cli(command)
        if not cli:
            raise ValueError("请安装支持产品参考链接的灵途 CLI")
        for pid, mid in dict.fromkeys(map(tuple, mine)):
            add(cli_data(cli, *command, pid, mid), source="mine", productId=pid, materialId=mid)
    return dict(site=SITE, product=product, binding=binding, accountId=account, images=images)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("product")
    parser.add_argument("--merchant", action="append", default=[], metavar="SH01")
    parser.add_argument("--mine", nargs=2, action="append", default=[], metavar=("PRODUCT_ID", "MATERIAL_ID"))
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        data = resolve(Path(__file__).resolve().parents[1], args.product, args.merchant, args.mine)
        with open(args.output, "x", encoding="utf-8", opener=lambda p, flags: os.open(p, flags, 0o600)) as f:
            json.dump(data, f, ensure_ascii=False)
        print(f"已取得 {len(data['images'])} 张限时参考图")
    except HTTPException as error:
        parser.error(str(error.detail))
    except (OSError, sqlite3.Error, ValueError, KeyError, TypeError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
