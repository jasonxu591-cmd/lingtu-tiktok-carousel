"""Record a local remake batch and its series for the project dashboard."""

import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
import tempfile
from types import SimpleNamespace
from urllib.parse import urlsplit
from uuid import uuid4
from zoneinfo import ZoneInfo


if __package__:
    from . import storyboard, storyboard_library
    from .remake_previews import archived_reference
else:
    import storyboard, storyboard_library
    from remake_previews import archived_reference


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def identifier(value):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,127}", value):
        raise ValueError("ID 须以字母或数字开头，仅包含字母、数字、短横线或下划线")
    return value


def recorded_path(root, value):
    """Use portable paths inside the project and explicit paths elsewhere."""
    if not value.strip():
        raise ValueError("路径不能为空")
    path = Path(value).expanduser()
    resolved = (root / path).resolve()
    if resolved.is_relative_to(root):
        return resolved.relative_to(root).as_posix()
    if not path.is_absolute():
        raise ValueError("相对路径超出项目目录，外部目录须给出绝对路径")
    return str(resolved)


@contextmanager
def locked_directory(root):
    directory = root
    for part in (".dashboard", "batches"):
        directory = directory / part
        if directory.is_symlink():
            raise ValueError("批次记录目录不能使用符号链接")
        directory.mkdir(mode=0o700, exist_ok=True)
    lockfile = directory / ".lock"
    if lockfile.is_symlink():
        raise ValueError("批次锁文件不能使用符号链接")
    flags = os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0)
    with os.fdopen(os.open(lockfile, flags, 0o600), "r+b") as lock:
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(lock.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        # Closing the descriptor also releases the lock when a writer exits.
        yield directory


def save(path, batch):
    stream = tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=path.parent, prefix=".batch-", delete=False
    )
    temporary = Path(stream.name)
    try:
        with stream:
            json.dump(batch, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        if path.parent.name=="batches" and path.parent.parent.name==".dashboard":
            storyboard_library.remember(path.parents[2],batch)
    finally:
        temporary.unlink(missing_ok=True)


def start(root, path, args, existing, *, series=()):
    if (not args.product.strip() or args.product in (".", "..")
            or "/" in args.product or "\\" in args.product):
        raise ValueError("product 须为产品原目录名")
    materials = root / "产品素材"
    product = materials / args.product
    if not product.is_dir() or not product.resolve().is_relative_to(materials.resolve()):
        raise ValueError("在本项目的产品素材目录中找不到该产品")
    if args.target < 1 or not args.source.strip():
        raise ValueError("请填写案例来源及大于零的目标套数")
    fields = {
        "id": path.stem,
        "product": args.product,
        "source": args.source.strip(),
        "target": args.target,
        "outputDir": recorded_path(root, args.output_dir),
    }
    if existing is None:
        save(path, {**fields, "createdAt": datetime.now(timezone.utc).isoformat(), "series": list(series)})
    elif any(existing.get(key) != value for key, value in fields.items()):
        raise ValueError("该批次 ID 已登记其他参数，可用 show 核对原记录")
    return path.stem


def register_remake(root, request_id, product, source, count, idea, *, claim=False):
    """Reserve one work per variant. Retrying a request never resets its series."""
    if not re.fullmatch(r"[a-f0-9]{32}", request_id) or not 1 <= count <= 100:
        raise ValueError("请填写 1 至 100 套")
    source = source.strip()
    if not source:
        raise ValueError("请填写爆款案例链接")
    batch_id = "remake-" + request_id
    brief = {"kind": "remake", "url": source, "idea": idea.strip()}
    with locked_directory(root) as directory:
        path = directory / (batch_id + ".json")
        if path.is_symlink():
            raise ValueError("批次记录不能使用符号链接")
        if path.exists():
            batch = json.loads(path.read_text(encoding="utf-8"))
            if (batch.get("product") != product or batch.get("target") != count
                    or batch.get("source") != source or len(batch["series"]) != count
                    or any(any(item.get("planningInput", {}).get(k) != v for k, v in brief.items())
                           for item in batch["series"])):
                raise ValueError("任务已登记，请到任务中心核对")
            if claim:
                pending = [item for item in batch["series"] if not item.get("discardedAt")
                           and not item.get("draft") and not item.get("planningStarted")]
                if pending:
                    for item in pending:
                        mark_planning(item)
                    save(path, batch)
            return batch_id
        archive = archived_reference(root, source)
        if archive:
            brief["sourceArchive"] = archive
        series = []
        try:
            parsed = urlsplit(source)
            case = parsed.path.rstrip("/").split("/")[-1] or parsed.netloc or source[:32]
        except ValueError:
            case = source[:32]
        for n in range(1, count + 1):
            key = f"s{n:02d}"
            work = f"{batch_id}-{key}"
            series.append({
                "id": key, "name": f"爆款复刻 · {case} · {n:02d}",
                "job": f".work/v2-production/works/{work}",
                "coverJob": f".work/v2-production/jobs/covers/{work}/c001",
                "planningInput": brief,
                **({"planningStarted": True} if claim else {}),
            })
        day = datetime.now(ZoneInfo("Asia/Shanghai")).date().isoformat()
        args = SimpleNamespace(product=product, target=count, source=source, output_dir=f"交付内容/{product}/{day}")
        return start(root, path, args, None, series=series)


def claim_input(text, claim):
    """Accept one JSON object (including pretty-printed JSON) or one request per line."""
    if not text.strip():
        raise ValueError("请提供策划资料")
    try:
        request = json.loads(text)
    except json.JSONDecodeError:
        lines = text.split("\n")
    else:
        print(claim(request))
        return 0

    failed = False
    for number, line in enumerate(lines, 1):
        if not line.strip():
            continue
        try:
            print(claim(json.loads(line)))
        except (KeyError, OSError, RuntimeError, TypeError, ValueError, sqlite3.Error) as error:
            print(f"第 {number} 行接手失败：{error}", file=sys.stderr)
            failed = True
    return 1 if failed else 0


def claim_remake_input(root, text):
    return claim_input(text, lambda request: claim_remake(root, request))


def claim_remake(root, request):
    if not isinstance(request, dict):
        raise ValueError("请提供爆款复刻资料")
    request_id, product, source, count, idea = (
        request.get(key) for key in ("requestId", "product", "source", "count", "idea"))
    if (not isinstance(request_id, str) or not isinstance(product, str) or len(product) > 255
            or not isinstance(source, str) or len(source) > 2048 or type(count) is not int
            or not isinstance(idea, str) or len(idea) > 4000):
        raise ValueError("请核对复刻编号、产品、链接、套数和想法")
    return register_remake(root, request_id, product, source, count, idea, claim=True)


PAGE_FIELDS = ("purpose", "visual", "copy", "references")


def normalize_draft(draft):
    if (not isinstance(draft, dict)
            or not isinstance(draft.get("pages"), list) or not 1 <= len(draft["pages"]) <= 50
            or any(not isinstance(draft.get(key), str) or not draft[key].strip()
                   for key in ("theme", "cover"))):
        raise ValueError("策划草案须填写主题、封面思路及每页安排")
    pages = []
    planned = any(isinstance(p, dict) and ("dependsOn" in p or "waitOnly" in p) for p in draft["pages"])
    for number, page in enumerate(draft["pages"], 1):
        if planned:
            deps = page.get("dependsOn") if isinstance(page, dict) else None
            if (not isinstance(deps, list) or any(type(i) is not int or not 1 <= i < number for i in deps)
                    or len(set(deps)) != len(deps)):
                raise ValueError(f"第 {number} 页须填写不重复的前页编号，独立页填空数组")
            waits = page.get("waitOnly", [])
            if (not isinstance(waits, list) or any(type(i) is not int or i not in deps for i in waits)
                    or len(set(waits)) != len(waits)):
                raise ValueError(f"第 {number} 页仅等待验收的页码必须属于本页依赖且不重复")
        if isinstance(page, str) and page.strip():
            pages.append(page.strip())
        elif (isinstance(page, dict)
              and all(isinstance(page.get(key), str) and page[key].strip() for key in PAGE_FIELDS)):
            normalized = {key: page[key].strip() for key in PAGE_FIELDS}
            if planned:
                normalized["dependsOn"] = sorted(deps)
                if waits:
                    normalized["waitOnly"] = sorted(waits)
            if "sketch" in page:
                normalized["sketch"] = storyboard.validate(page["sketch"])
            if "patternRole" in page:
                role = page["patternRole"]
                if not isinstance(role, str) or not role.strip():
                    raise ValueError("范式页角色须为非空文字")
                normalized["patternRole"] = role.strip()
            pages.append(normalized)
        else:
            raise ValueError("每页须填写页面任务、画面、上图文案和参考素材")
    result = {"theme": draft["theme"].strip(), "cover": draft["cover"].strip(), "pages": pages}
    if "scene" in draft:
        result["scene"] = storyboard.scene(draft["scene"])
    if "pattern" in draft:
        pattern = draft["pattern"]
        fields = ("id", "name", "type", "reason")
        if (not isinstance(pattern, dict)
                or any(not isinstance(pattern.get(key), str) or not pattern[key].strip() for key in fields)
                or not isinstance(pattern.get("sequence"), list) or not pattern["sequence"]
                or any(not isinstance(role, str) or not role.strip() for role in pattern["sequence"])):
            raise ValueError("范式须填写编号、名称、类型、选用依据和原始页序")
        result["pattern"] = {**{key: pattern[key].strip() for key in fields},
                             "sequence": [role.strip() for role in pattern["sequence"]]}
    return result


def read_draft(path, root=PROJECT_ROOT, product=""):
    draft = json.loads(Path(path).read_text(encoding="utf-8"))
    if isinstance(draft, dict) and isinstance(draft.get("pages"), list):
        for page in draft["pages"]:
            sketch = page.get("sketch") if isinstance(page, dict) else None
            if not isinstance(sketch, dict) or not isinstance(sketch.get("layers"), list):
                continue
            for layer in sketch["layers"]:
                if isinstance(layer, list) and len(layer) == 7 and layer[0] == "product" and isinstance(layer[6], str):
                    if __package__:
                        from .product_models import render
                    else:
                        from product_models import render
                    layer[6] = render(root, product, layer[6])["snapshot"]
    return normalize_draft(draft)


def mark_planning(item):
    if not item.get("planningInput") or item.get("discardedAt") or item.get("draft"):
        raise ValueError("系列不在待接手或策划中")
    item["planningStarted"] = True


def start_planning(path, args, batch):
    entries = {item["id"]: item for item in batch["series"]}
    series_ids = list(dict.fromkeys(identifier(value) for value in args.id))
    for series_id in series_ids:
        if series_id not in entries:
            raise ValueError(f"本批未找到系列 {series_id}")
        mark_planning(entries[series_id])
    save(path, batch)
    return "\n".join(series_ids)


def save_draft(path, args, batch):
    series_id = identifier(args.id)
    for item in batch["series"]:
        if item["id"] != series_id or item.get("discardedAt"):
            continue
        if not item.get("planningInput"):
            break
        draft = read_draft(args.draft, path.parents[2], batch.get("product", ""))
        if item.get("draft") == draft:
            return series_id
        if item.get("draft"):
            raise ValueError("该系列已保存策划草案，请先核对原记录")
        item["draft"] = draft
        save(path, batch)
        return series_id
    raise ValueError("本批未找到该待接手系列")


def register_series(root, path, args, batch):
    series_id = identifier(args.id)
    if not args.name.strip() or not args.job.strip():
        raise ValueError("系列名称与任务目录不能为空")
    job = Path(args.job)
    if job.name == "job.json":
        job = job.parent
    item = {"id": series_id, "name": args.name.strip(), "job": recorded_path(root, str(job))}
    summary = args.summary.strip() if args.summary is not None else None
    if summary is not None and (not summary or len(summary) > 120 or len(summary.splitlines()) != 1):
        raise ValueError("系列说明须为一行，最多 120 个字符")
    details = {}
    if summary is not None:
        details["summary"] = summary
    if args.draft:
        details["draft"] = read_draft(args.draft, root, batch.get("product", ""))
    if args.cover_job:
        details["coverJob"] = recorded_path(root, args.cover_job)
    for existing in batch["series"]:
        if all(existing.get(key) == value for key, value in item.items()):
            if any(existing.get(key) != value for key, value in details.items()):
                existing.update(details)
                save(path, batch)
            return series_id
        if existing["id"] == series_id or existing["job"] == item["job"]:
            raise ValueError("该系列 ID 或任务目录已在本批登记，请用 show 核对")
    batch["series"].append({**item, **details})
    save(path, batch)
    return series_id


def update_attention(path, args, batch):
    series_id = identifier(args.id)
    message = (args.message or "").strip()
    if not args.clear and not message:
        raise ValueError("请用一句话说明需要确认的内容")
    for item in batch["series"]:
        if item["id"] != series_id:
            continue
        if message != item.get("attention", ""):
            if message:
                item["attention"] = message
            else:
                item.pop("attention", None)
            save(path, batch)
        return series_id
    raise ValueError("本批尚未登记该系列")


def main():
    parser = argparse.ArgumentParser(description="登记本项目的本地图文复刻批次")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("claim-remake", help="从标准输入读取爆款复刻 JSON，每行一个案例，登记并开始策划")
    create = commands.add_parser("start", help="登记一次复刻请求并打印批次 ID")
    create.add_argument("--product", required=True, help="产品素材中的原目录名")
    create.add_argument("--source", required=True, help="案例链接")
    create.add_argument("--target", required=True, type=int, help="本批目标套数")
    create.add_argument("--output-dir", required=True, help="本批已确定的交付目录")
    create.add_argument("--id", help="可选的固定批次 ID，重复登记沿用原记录")
    series = commands.add_parser("series", help="将一套系列关联到独立的任务档案目录")
    series.add_argument("--batch", required=True)
    series.add_argument("--id", required=True, help="本批内稳定的系列 ID，如 s01")
    series.add_argument("--name", required=True)
    series.add_argument("--job", required=True, help="将传给生成脚本 --job 的任务目录")
    series.add_argument("--summary", help="一句话说明这套图文的主题或商品看点")
    series.add_argument("--draft", help="策划草案 JSON 文件，包含 theme、cover、pages")
    series.add_argument("--cover-job", help="首图生成任务目录，供任务中心跟踪")
    planning = commands.add_parser("planning", help="Agent 接手选定系列，标记为策划中")
    planning.add_argument("--batch", required=True)
    planning.add_argument("--id", nargs="+", required=True, help="同一批次内需要接手的系列 ID")
    draft = commands.add_parser("draft", help="把策划草案写入已登记的系列")
    draft.add_argument("--batch", required=True, help="已登记的批次 ID")
    draft.add_argument("--id", required=True, help="已登记的系列 ID")
    draft.add_argument("--draft", required=True, help="含 theme、cover、pages 的 JSON 文件")
    attention = commands.add_parser("attention", help="为已登记系列设置或清除待确认事项")
    attention.add_argument("--batch", required=True)
    attention.add_argument("--id", required=True, help="已登记的系列 ID")
    action = attention.add_mutually_exclusive_group(required=True)
    action.add_argument("--message", help="一句话说明需要用户确认的内容")
    action.add_argument("--clear", action="store_true", help="清除该系列的待确认提醒")
    show = commands.add_parser("show", help="显示已登记的批次与系列")
    show.add_argument("--batch", required=True)
    args = parser.parse_args()
    try:
        if args.command == "claim-remake":
            return claim_remake_input(PROJECT_ROOT, sys.stdin.read())
        if args.command == "start":
            batch_id = args.id if args.id is not None else uuid4().hex
        else:
            batch_id = args.batch
        filename = identifier(batch_id) + ".json"
        with locked_directory(PROJECT_ROOT) as directory:
            path = directory / filename
            if path.is_symlink():
                raise ValueError("批次记录不能使用符号链接")
            batch = None
            if path.exists():
                batch = json.loads(path.read_text(encoding="utf-8"))
                if (not isinstance(batch, dict) or batch.get("id") != batch_id
                        or not isinstance(batch.get("series"), list)):
                    raise ValueError("批次记录格式不完整，请核对原文件")
            if args.command == "start":
                result = start(PROJECT_ROOT, path, args, batch)
            elif batch is None:
                raise ValueError("找不到该批次 ID")
            elif args.command == "series":
                result = register_series(PROJECT_ROOT, path, args, batch)
            elif args.command == "planning":
                result = start_planning(path, args, batch)
            elif args.command == "draft":
                result = save_draft(path, args, batch)
            elif args.command == "attention":
                result = update_attention(path, args, batch)
            else:
                result = json.dumps(batch, ensure_ascii=False, indent=2)
        print(result)
        if args.command == "start" and sys.platform == "darwin":
            try:
                from start_web import ensure_running
                ensure_running()
            except (ImportError, OSError) as error:
                print(f"批次已登记，网页后台暂未启动：{error}", file=sys.stderr)
    except (KeyError, OSError, RuntimeError, TypeError, ValueError) as error:
        print(f"看板登记失败：{error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
