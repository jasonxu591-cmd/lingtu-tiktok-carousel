"""Check and return a cover collage for a task created by the local workbench."""

import argparse
import base64
from http.client import HTTPConnection, HTTPException
import json
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit
import uuid


ROOT = Path(__file__).resolve().parents[4]
REQUESTS = ROOT / ".dashboard" / "cover-requests"
MAX_BYTES = 25 * 1024 * 1024


def read_image(image):
    with Path(image).expanduser().open("rb") as stream:
        content = stream.read(MAX_BYTES + 1)
    if not content or len(content) > MAX_BYTES:
        raise ValueError("合集图片应为 25 MB 以内的有效文件")
    return content


def preview_grid(image, captions_file, output_dir):
    sys.path.insert(0, str(ROOT))
    from dashboard.cover_planning import normalize_captions, write_grid_slices

    captions = normalize_captions(json.loads(Path(captions_file).expanduser().read_text(encoding="utf-8")))
    output = Path(output_dir).expanduser().resolve()
    if output.exists():
        raise ValueError("请指定尚未创建的预览目录")
    with TemporaryDirectory(prefix=".cover-preview-", dir=output.parent) as temporary:
        staged = Path(temporary)
        write_grid_slices(read_image(image), staged, captions)
        (staged / "captioned").rename(output)
    return {"status": "preview", "count": 16, "directory": str(output)}


def read_task_record(filename):
    path = (ROOT / filename).resolve()
    if path.parent != REQUESTS or not re.fullmatch(r"[0-9a-f]{32}\.json", path.name):
        raise ValueError("请使用该项目工作台复制的任务文件")
    record = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(record, dict):
        raise ValueError("封面任务文件格式无效")
    origin = record.get("origin")
    if (record.get("gridId") != path.stem or not isinstance(origin, str)
            or not re.fullmatch(r"http://(?:127\.0\.0\.1|localhost)(?::[1-9][0-9]{0,4})?", origin)):
        raise ValueError("任务文件的批次或本机工作台地址无效")
    product = record.get("product") if isinstance(record.get("product"), str) else ""
    idea = record.get("idea") if isinstance(record.get("idea"), str) else ""
    return path.stem, origin, product, idea


def read_task(filename):
    grid_id, origin, _, _ = read_task_record(filename)
    return grid_id, origin


def create_group(origin, product, idea):
    if not product:
        raise ValueError("原任务文件缺少商品名称，无法自动新建封面分组")
    grid_id = uuid.uuid4().hex
    address = urlsplit(origin)
    connection = HTTPConnection(address.hostname, address.port, timeout=30)
    try:
        payload = json.dumps({"product": product, "idea": idea or ""}, ensure_ascii=False).encode("utf-8")
        headers = {"Origin": origin, "Content-Type": "application/json"}
        connection.request("POST", f"/api/cover-planning/{grid_id}/request", body=payload, headers=headers)
        response = connection.getresponse()
        result = json.load(response)
        if response.status != 200 or not isinstance(result.get("taskFile"), str):
            raise ValueError(result.get("detail", "工作台未接受新建封面分组请求"))
        return grid_id, result["taskFile"]
    finally:
        connection.close()


def request_grid(grid_id, origin, image, captions_file=None):
    address = urlsplit(origin)
    connection = HTTPConnection(address.hostname, address.port, timeout=30)
    try:
        path = f"/api/cover-planning/{grid_id}"
        if image is None:
            connection.request("GET", path)
        else:
            content = read_image(image)
            headers = {"Origin": origin}
            if captions_file is not None:
                captions = json.loads(Path(captions_file).expanduser().read_text(encoding="utf-8"))
                payload = json.dumps(captions, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
                encoded = base64.b64encode(payload).decode("ascii")
                if len(encoded) > 6144:
                    raise ValueError("文案文件过大，请使用包含 16 条简短文案的 JSON 数组")
                headers["X-Cover-Captions"] = encoded
            connection.request("PUT", path, body=content, headers=headers)
        response = connection.getresponse()
        if image is None and response.status == 404:
            return {"status": "waiting"}
        result = json.load(response)
        if response.status != 200:
            raise ValueError(result.get("detail", "工作台未接受合集"))
        if result.get("cells") != list(range(1, 17)) or len(result.get("codes", {})) != 16:
            raise ValueError("工作台未确认全部 16 张封面")
        return {"status": "ready", "count": 16, "codes": result["codes"]}
    finally:
        connection.close()


def main():
    parser = argparse.ArgumentParser(description="预览、查询或回传工作台封面合集")
    commands = parser.add_subparsers(dest="command", required=True)
    for command in ("status", "upload"):
        action = commands.add_parser(command)
        action.add_argument("task_file")
        if command == "upload":
            action.add_argument("image")
            action.add_argument("--captions", metavar="JSON", help="按切片排列的 16 条中文文案及位置")
            action.add_argument("--new-group", action="store_true", help="保留原组，基于原任务自动在工作台新建一组封面并上传")
            action.add_argument("--idea", help="配合 --new-group 使用，记录本轮迭代的新方向说明")
    preview = commands.add_parser("preview")
    preview.add_argument("image")
    preview.add_argument("--captions", required=True, metavar="JSON")
    preview.add_argument("--output-dir", required=True)
    args = parser.parse_args()
    try:
        if args.command == "preview":
            result = preview_grid(args.image, args.captions, args.output_dir)
        else:
            grid_id, origin, product, idea = read_task_record(args.task_file)
            new_task_file = None
            if args.command == "upload" and args.new_group:
                grid_id, new_task_file = create_group(origin, product, args.idea if args.idea is not None else idea)
            result = request_grid(grid_id, origin, getattr(args, "image", None), getattr(args, "captions", None))
            if new_task_file is not None:
                result["gridId"] = grid_id
                result["taskFile"] = new_task_file
    except (OSError, HTTPException, ImportError, ValueError) as error:
        parser.exit(1, f"封面任务处理失败：{error}\n")
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
