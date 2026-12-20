#!/usr/bin/env python3
"""本地产品素材整理。scan → 看图 → build → 验收 → publish。"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from contextlib import closing

from PIL import Image, ImageDraw

import build_preview
import check_library
import compress_product_intake
import inventory
import prepare_reference

INDEX = "AI参考图/素材索引.json"
CATALOG = "产品素材清单.md"
PREVIEW = "AI参考图/选图预览.jpg"
RAW = "来源素材/整理记录.json"
WORK = ".素材整理"
VIDEOS = {".mov", ".mp4", ".m4v", ".webm", ".mkv"}
PREFIX = {"product_references": "P", "selected_photos": "A",
          "comparison_photos": "C", "shop_assets": "D"}
sha = check_library.sha256


def read(path, default=None):
    if default is not None and not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8-sig"))


def write(path, value):
    if not isinstance(value, str):
        value = json.dumps(value, ensure_ascii=False, indent=2) + "\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        stream.write(value.encode("utf-8"))
    os.replace(stream.name, path)


def local(root, name):
    path = root / name
    if not path.is_relative_to(root) or path.resolve() != path:
        raise ValueError(f"路径越界或含链接：{name}")
    return path


def snapshot(root, names):
    return {name: sha(local(root, name)) if local(root, name).exists() else None for name in names}


def assets(data):
    return [row for group in data.get("asset_groups", []) for row in data[group]]


def frame(path, output, seconds):
    if not shutil.which("ffmpeg"):
        raise ValueError("视频抽帧需要 ffmpeg，已保留原片")
    result = subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-ss", str(seconds),
                             "-i", str(path), "-frames:v", "1", "-y", str(output)],
                            capture_output=True, timeout=60)
    if result.returncode or not output.is_file():
        raise ValueError(f"视频 {seconds} 秒处无法取帧")
    return prepare_reference.decode(output)


def scan(root, inputs):
    work = root / WORK
    data = read(root / INDEX, {})
    history = read(root / RAW, {"version": 1, "files": {}})
    if history.get("version") != 1 or not isinstance(history.get("files"), dict):
        raise ValueError(f"{RAW} 已被其他资料占用")
    old = history["files"]
    known = {item[k] for item in old.values() for k in ("sha256", "original_sha256")}
    linked = {s for row in assets(data) for s in [row["path"], *row.get("sources", [])]}
    known.update(row["sha256"] for row in assets(data))
    for row in assets(data):
        known.update(row.get("local_revision", {}).get("replaced_sha256", []))
    if data.get("raw_index") and data["raw_index"] != RAW:
        for capture in read(local(root, data["raw_index"])).get("captures", []):
            linked.update(capture[k] for k in ("path", "heic", "mov") if capture.get(k))
            linked.update(f["path"] for f in capture.get("files", []) if f.get("path"))
    for name in linked:
        if name not in old and name.startswith("来源素材/") and local(root, name).is_file():
            known.add(sha(root / name))
    if any(Path(i).parts[:1] != ("来源素材",) for i in inputs):
        raise ValueError("本批输入须位于 来源素材/ 内")
    listing = inventory.inventory(root, inputs or ["来源素材"])
    files = [item for cap in listing["captures"] for item in cap["files"]]
    base = snapshot(root, [INDEX, CATALOG, PREVIEW, RAW])
    batch = {"base": base, "files": {}, "images": {}, "warnings": [], "sheets": []}
    cache = read(work / "压缩记录.json", {})
    legacy = bool(data.get("asset_groups")) and (not old or history.get("legacy"))
    batch["legacy"] = bool(legacy)
    if legacy and not inputs:
        print("旧图库，未指定本批路径。仅盘点未登记图片，不压缩旧原片。")
    thumbs = []
    for item in files:
        name, digest = item["path"], item["sha256"]
        if name in old and old[name]["sha256"] != digest:
            raise ValueError(f"已登记原片发生变化，请另存新文件并按更正流程处理：{name}")
        if digest in known or name in linked:
            continue
        path = local(root, name)
        original = cache.get(digest, digest)
        if original in known:
            continue
        known.update([digest, original])
        if (not legacy or inputs) and digest not in cache:
            try:
                result = compress_product_intake.compress(path)
                if result.startswith("压缩完成"):
                    digest = sha(path)
                    cache[digest] = original
                    write(work / "压缩记录.json", cache)
            except (ValueError, OSError) as exc:
                batch["warnings"].append(f"{name} 压缩跳过：{exc}")
        known.add(digest)
        info = {"sha256": digest, "original_sha256": original, "bytes": path.stat().st_size}
        batch["files"][name] = info
        if path.suffix.lower() == ".mov" and any(
                p.stem.casefold() == path.stem.casefold() and p.suffix.lower() in
                {".heic", ".heif", ".jpg", ".jpeg"} for p in path.parent.iterdir()):
            info["paired"] = True
            continue
        key = f"S{len(thumbs)+1:03d}"
        thumb = local(work, f"{key}.jpg")
        try:
            video = path.suffix.lower() in VIDEOS
            if video:
                with tempfile.TemporaryDirectory(dir=work) as tmp:
                    image = frame(path, Path(tmp) / "frame.png", 0)
            else:
                image = prepare_reference.decode(path)
            batch["images"][key] = {"path": name, "dimensions": list(image.size), "video": video}
            image.thumbnail((320, 320))
            prepare_reference.on_white(image).save(thumb, quality=90)
            thumbs.append((key, thumb, f"{'video ' if video else ''}{batch['images'][key]['dimensions']}"))
        except (ValueError, OSError, subprocess.TimeoutExpired) as exc:
            batch["warnings"].append(f"{name} 无法预览：{exc}")
            del batch["files"][name]
    print(f"扫描 {len(files)} 个文件，待分析 {len(thumbs)} 张", *batch["warnings"], sep="\n")
    if not thumbs:
        (work / "批次.json").unlink(missing_ok=True)
        if batch["warnings"]:
            raise ValueError("没有可分析的图片，请检查提示")
        return
    for i in range(0, len(thumbs), 25):
        sheet, _ = build_preview.draw_sheet([("来源素材", thumbs[i:i+25])])
        target = local(work, f"原图总览-{i//25+1:02d}.jpg")
        sheet.save(target, quality=91)
        batch["sheets"].append(target.name)
    for _, thumb, _ in thumbs:
        thumb.unlink()
    batch["captures"] = []
    for capture in listing["captures"]:
        entries = [dict(path=f["path"], **batch["files"][f["path"]])
                   for f in capture["files"] if f["path"] in batch["files"]]
        if entries:
            batch["captures"].append(dict(capture, files=entries))
    # Use content-derived names so a new batch cannot inherit decisions from another scan.
    token = hashlib.sha256(json.dumps(batch, sort_keys=True).encode()).hexdigest()[:16]
    batch["analysis"] = f"分析-{token}.json"
    template = {"select": [], "confirmed": {}, "pending": {}, "reshoot": []}
    if not (work / batch["analysis"]).exists():
        write(work / batch["analysis"], template)
    write(work / "批次.json", batch)
    print("第一轮看图：", work / "批次.json", *batch["sheets"], work / batch["analysis"])


def box(coords, image):
    if not isinstance(coords, list) or len(coords) != 4 or any(type(v) != int for v in coords):
        raise ValueError("裁切和遮盖框需要四个整数坐标")
    l, t, r, b = coords
    if not (0 <= l < r <= image.width and 0 <= t < b <= image.height):
        raise ValueError(f"选框 {coords} 超出原图 {image.size}")
    return l, t, r, b


def render(root, batch, spec):
    source = batch["images"][spec["source"]]
    path = root / source["path"]
    if not source["video"] and "seconds" in spec:
        raise ValueError("只有视频可以指定 seconds")
    if source["video"]:
        seconds = spec.get("seconds", 0)
        if not isinstance(seconds, (int, float)) or not 0 <= seconds < 1e7:
            raise ValueError("无效的视频时间点")
        with tempfile.TemporaryDirectory() as tmp:
            image = frame(path, Path(tmp) / "frame.png", seconds)
    else:
        image = prepare_reference.decode(path)
    for mask in spec.get("masks", []):
        l, t, r, b = box(mask, image)
        ImageDraw.Draw(image).rectangle((l, t, r-1, b-1), fill="gray")
    if "crop" in spec:
        image = image.crop(box(spec["crop"], image))
    return image, source["path"]


def generate(root, draft, data, batch, plan):
    rows = assets(data)
    reserved = {r["id"] for r in rows} | set(data.get("trashed_assets", {}))
    by_hash = {r["sha256"]: r for r in rows}
    created = []
    mapping = []
    routes = {}
    if not plan["select"]:
        raise ValueError("尚未选图。无合适素材时暂停入库并说明缺口")
    for spec in plan["select"]:
        unknown = set(spec) - {"source", "view", "pages", "color", "model", "group", "use_mode",
                               "features", "limitations", "note", "crop", "masks", "pair", "seconds", "max_edge"}
        if "pair" in spec:
            unknown.update(set(spec["pair"]) - {"source", "crop", "masks", "seconds"})
        if unknown:
            raise ValueError(f"未识别的选图参数：{sorted(unknown)}")
        view = spec["view"].strip()
        group = spec.get("group", "comparison_photos" if "pair" in spec else "product_references")
        if group not in PREFIX and group not in data["asset_groups"]:
            raise ValueError(f"未登记的素材组：{group}")
        edge = spec.get("max_edge", 1600)
        if type(edge) != int or not 2 <= edge <= 8192:
            raise ValueError("参考图长边范围为 2 到 8192")
        image, source = render(root, batch, spec)
        sources = [source]
        if "pair" in spec:
            right, other = render(root, batch, spec["pair"])
            image = prepare_reference.side_by_side(image, right, edge)
            sources.append(other)
        image.thumbnail((edge, edge), Image.Resampling.LANCZOS)
        prefix = PREFIX.get(group, "R")
        n = 1
        while f"{prefix}{n:02d}" in reserved:
            n += 1
        key = f"{prefix}{n:02d}"
        label = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", view)[:45]
        # Keep compatible, unedited originals when no resize or orientation fix is needed.
        original = root / source
        suffix = original.suffix.lower()
        copy_original = suffix in prepare_reference.FORMATS and not any(
            name in spec for name in ("crop", "masks", "pair"))
        if copy_original:
            with Image.open(original) as photo:
                copy_original = (photo.size == image.size and photo.getexif().get(274, 1) == 1
                                 and not getattr(photo, "is_animated", False)
                                 and photo.format == prepare_reference.FORMATS[suffix])
        relative = f"AI参考图/单图/{key}-{label}" + (suffix if copy_original else ".jpg")
        output = draft / relative
        output.parent.mkdir(exist_ok=True)
        if output.exists() or local(root, relative).exists():
            raise ValueError(f"已有同名文件：{relative}")
        if copy_original:
            shutil.copyfile(original, output)
        else:
            prepare_reference.on_white(image).save(output, quality=92, icc_profile=prepare_reference.SRGB_BYTES)
        digest = sha(output)
        mode = spec.get("use_mode", "生图主参考")
        pages = check_library.strings(spec.get("pages", []), "pages")
        if mode not in check_library.GENERATION_MODES | check_library.READ_ONLY_MODES:
            raise ValueError(f"无效用途：{mode}")
        if mode in check_library.GENERATION_MODES and not pages:
            raise ValueError(f"{view} 缺少页面用途 pages")
        if mode in check_library.READ_ONLY_MODES and pages:
            raise ValueError("仅供核对的图片不能作为生图页面参考")
        if digest in by_hash:
            output.unlink()
            row = by_hash[digest]
            key = row["id"]
            if row["use_mode"] != mode or row.get("color") != spec.get("color"):
                raise ValueError(f"重复图 {key} 的用途或色款不一致")
        else:
            row = dict(id=key, path=relative, sources=sources, color=spec.get("color"),
                       view=view, uses=pages or [mode], use_mode=mode, dimensions=list(image.size),
                       sha256=digest, processing=spec)
            for field in ("features", "limitations", "note", "model"):
                if field in spec:
                    row[field] = spec[field]
            for field in ("asset_groups", "preview_groups"):
                if group not in data[field]:
                    data[field].append(group)
            data.setdefault(group, []).append(row)
            by_hash[digest] = row
            reserved.add(key)
            created.append(relative)
        mapping.append((spec["source"], key))
        for page in pages:
            route = (page, spec.get("color") or "通用", spec.get("model", ""))
            ids = routes.setdefault(route, [])
            if key not in ids:
                ids.append(key)
    for (page, color, model), keys in routes.items():
        route = next((r for r in data["page_lookup"] if
                      (r["page"], r["color"], r.get("model", "")) == (page, color, model)), None)
        if not route:
            route = dict(page=page, color=color, primary=keys[:1], optional=[], use=page)
            if model:
                route["model"] = model
            data["page_lookup"].append(route)
        route["optional"].extend(k for k in keys if k not in route["primary"] + route["optional"])
    return created, mapping


def catalog_update(draft, data, plan, created):
    path = draft / CATALOG
    text = path.read_text(encoding="utf-8")
    if "[选图预览]" not in text and PREVIEW not in text:
        text = text.replace("## 从哪开始", f"## 从哪开始\n\n[选图预览]({PREVIEW})", 1)
    additions = {}
    facts = []
    for field, title in [("confirmed", "已确认"), ("pending", "待确认")]:
        for key, value in plan.get(field, {}).items():
            if not isinstance(value, str) or not value.strip():
                raise ValueError("产品事实须填写文字和依据")
            other = "pending" if field == "confirmed" else "confirmed"
            if key in data[other]:
                raise ValueError(f"确认与待确认项冲突，请先核对：{key}")
            if key in data[field]:
                if data[field][key] != value:
                    raise ValueError(f"请先按更正流程核对已有记录：{key}")
                continue
            data[field][key] = value
            facts.append(f"- {title} · {key}：{value}")
    additions["确认与待确认"] = facts
    additions["素材分类与来源"] = [
        f"- [{r['id']} {r['view']}](<{r['path']}>) · {r['use_mode']} · " +
        "、".join(f"`{name}`" for name in r["sources"]) for r in assets(data) if r["path"] in created]
    additions["后续可补拍"] = ["- " + item for item in check_library.strings(plan.get("reshoot", []), "reshoot")]
    if not additions["后续可补拍"] and not text.split("## 后续可补拍")[-1].strip():
        additions["后续可补拍"] = ["暂无"]
    for heading, lines in additions.items():
        if not lines:
            continue
        start = text.index("## " + heading + "\n")
        end = text.find("\n## ", start)
        end = end if end >= 0 else len(text)
        section = text[start:end].rstrip()
        if heading == "后续可补拍" and section.endswith("\n暂无"):
            section = section[:-2].rstrip()
        text = text[:start] + section + "\n\n" + "\n".join(lines) + "\n" + text[end:]
    # Keep manual tables and replace only the rows managed by this script.
    begin, end = "<!-- intake:pages -->", "<!-- /intake:pages -->"
    table = [begin, "", check_library.PAGE_TABLE_HEADER, "| --- | --- | --- | --- | --- |"]
    for route in data["page_lookup"]:
        values = [route["page"], " / ".join(filter(None, [route.get("model"), route["color"]])),
                  "、".join(route["primary"]), "、".join(route["optional"]), route.get("use", "")]
        table.append("| " + " | ".join(v.replace("|", "／") for v in values) + " |")
    table.extend(["", end])
    start = text.index("## 按页面选图\n") + len("## 按页面选图\n")
    stop = text.index("## 素材分类与来源", start)
    manual = text[start:stop].strip()
    if begin in manual:
        manual = manual[:manual.index(begin)] + manual[manual.index(end)+len(end):]
    if manual.strip() == "\n".join(table[2:4]):
        manual = ""
    text = text[:start] + "\n" + "\n".join(table) + "\n\n" + (manual.strip()+"\n\n" if manual.strip() else "") + text[stop:]
    write(path, text)


def verify_batch(root, batch):
    if snapshot(root, batch["base"]) != batch["base"]:
        raise ValueError("正式图库已变化，请重新 scan")
    for name, item in batch["files"].items():
        if sha(local(root, name)) != item["sha256"]:
            raise ValueError(f"来源文件已变化，请重新 scan：{name}")


def mirror(src, dst):
    # Temporary validation tree only. Never edit linked files in place.
    try:
        os.link(src, dst)
    except OSError:
        shutil.copy2(src, dst)


def build(root, batch):
    work = root / WORK
    analysis = local(work, batch["analysis"])
    analysis_hash = sha(analysis)
    plan = read(analysis)
    unknown = set(plan) - {"select", "confirmed", "pending", "reshoot"}
    if unknown:
        raise ValueError(f"未识别的分析字段：{sorted(unknown)}")
    if not isinstance(plan.get("select"), list):
        raise ValueError("select 须为数组")
    verify_batch(root, batch)
    with tempfile.TemporaryDirectory(dir=work) as tmp:
        draft = Path(tmp) / root.name
        for name in ("来源素材", "AI参考图"):
            if (root / name).exists():
                shutil.copytree(root / name, draft / name, copy_function=mirror,
                                ignore=lambda p, names: [n for n in names if (Path(p)/n).is_symlink()])
        if (root / CATALOG).exists():
            shutil.copyfile(root / CATALOG, draft / CATALOG)
        subprocess.run([sys.executable, str(Path(__file__).with_name("init_product_library.py")),
                        str(draft)], check=True)
        data = read(draft / INDEX)
        if data.get("preview") not in (None, "", PREVIEW):
            raise ValueError("已有图库使用自定义预览路径，请保留该路径并单独核对")
        data["preview"] = PREVIEW
        created, mapping = generate(root, draft, data, batch, plan)
        if not data["page_lookup"]:
            raise ValueError("至少指定一个生图页面用途 pages")
        catalog_update(draft, data, plan, created)
        history = read(root / RAW, {"version": 1, "files": {}})
        history["files"].update(batch["files"])
        history["legacy"] = batch["legacy"]
        history.setdefault("captures", []).extend(batch["captures"])
        if not data.get("raw_index"):
            data["raw_index"] = RAW
        write(draft / RAW, history)
        write(draft / INDEX, data)
        build_preview.build(draft, INDEX)
        check_library.check(draft, INDEX)
        verify_batch(root, batch)
        if sha(analysis) != analysis_hash:
            raise ValueError("分析内容在加工期间发生变化，请重新 build")
        outputs = created + [RAW, PREVIEW, CATALOG, INDEX]
        hashes = snapshot(draft, outputs)
        receipt = {"batch": sha(work / "批次.json"), "plan": analysis_hash, "files": hashes,
                   "mapping": mapping}
        token = hashlib.sha256(json.dumps(receipt, sort_keys=True).encode()).hexdigest()[:16]
        target = work / "待验收" / token
        for name in outputs:
            local(work, f"待验收/{token}/{name}")
            dest = target / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            os.replace(draft / name, dest)
        write(work / "待验收.json", dict(receipt, token=token))
        print("第二轮验收：", target, "\n编号对应：", mapping, "\n通过后 publish --approve", token)


def publish(root, batch, approval):
    work = root / WORK
    receipt = read(work / "待验收.json")
    if not approval or approval != receipt.pop("token") or approval != hashlib.sha256(
            json.dumps(receipt, sort_keys=True).encode()).hexdigest()[:16]:
        raise ValueError("请先验收本次预览和单图，使用对应的 --approve 验收编号")
    draft = local(work, f"待验收/{approval}")
    hashes = receipt["files"]
    if (sha(work / "批次.json") != receipt["batch"] or
            sha(local(work, batch["analysis"])) != receipt["plan"] or
            snapshot(draft, hashes) != hashes):
        raise ValueError("分析或待验收内容已变化，请重新 build 并复核")
    if snapshot(root, hashes) == hashes:
        print("该批次已完成入库")
        return
    verify_batch(root, batch)
    for name in hashes:
        if name not in batch["base"] and local(root, name).exists():
            raise ValueError(f"同名文件已存在：{name}")
    # Install the index last. Restore all changed files on a failed full-library check.
    with tempfile.TemporaryDirectory(dir=work) as tmp:
        backup = Path(tmp)
        installed = []
        try:
            for name in hashes:
                path = local(root, name)
                path.parent.mkdir(parents=True, exist_ok=True)
                old = backup / name
                old.parent.mkdir(parents=True, exist_ok=True)
                if path.exists():
                    shutil.copy2(path, old)
                temp = backup / "install"
                shutil.copyfile(draft / name, temp)
                os.replace(temp, path)
                installed.append(name)
            counts = check_library.check(root, INDEX)
            if snapshot(root, hashes) != hashes:
                raise ValueError("入库内容与验收记录不一致")
        except BaseException:
            for name in reversed(installed):
                if (backup / name).exists():
                    os.replace(backup / name, root / name)
                else:
                    (root / name).unlink()
            raise
    write(work / "已入库.json", dict(receipt, token=approval))
    print(f"已入库：{counts[0]} 个素材编号，{counts[1]} 条页面选图记录")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["scan", "build", "publish"])
    parser.add_argument("product", type=Path)
    parser.add_argument("inputs", nargs="*", help="scan 时可指定本批来源素材相对路径")
    parser.add_argument("--approve", help="第二轮验收通过的编号")
    args = parser.parse_args()
    try:
        root = args.product.expanduser().absolute()
        if root.is_symlink() or not root.name or root.name.startswith("."):
            raise ValueError("请选择普通产品目录")
        root = root.resolve()
        if args.action == "scan":
            local(root, "来源素材").mkdir(parents=True, exist_ok=True)
        elif args.inputs:
            raise ValueError("只有 scan 接受来源路径")
        work = local(root, WORK)
        work.mkdir(exist_ok=True)
        for name in (INDEX, CATALOG, PREVIEW, RAW, WORK+"/lock.db", WORK+"/批次.json", WORK+"/待验收.json"):
            local(root, name)
        with closing(sqlite3.connect(work / "lock.db", timeout=5)) as lock:
            lock.execute("BEGIN IMMEDIATE")
            if args.action == "scan":
                scan(root, args.inputs)
            else:
                batch = read(work / "批次.json")
                if args.action == "build":
                    build(root, batch)
                else:
                    publish(root, batch, args.approve)
    except (OSError, ValueError, RuntimeError, KeyError, TypeError, AttributeError,
            sqlite3.Error, subprocess.SubprocessError) as exc:
        parser.exit(1, f"整理未完成：{exc}\n")


if __name__ == "__main__":
    main()
