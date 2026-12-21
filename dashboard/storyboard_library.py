"""Local reusable storyboard data. Store inert, bounded snapshots, never media or job credentials."""

from pathlib import Path
import hashlib
import json
import os
import tempfile
import logging
import re
from datetime import datetime, timezone

if __package__:
    from . import storyboard as sb
else:
    import storyboard as sb


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:20]


def folder(root, kind):
    base = Path(root) / ".dashboard" / "storyboard-library"
    target = base / kind
    if base.is_symlink() or target.is_symlink():
        raise ValueError("分镜库不能使用符号链接")
    return target


def store(root, kind, key, value):
    directory = folder(root, kind)
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = directory / (digest(key) + ".json")
    if path.is_file() and not path.is_symlink():
        return
    with tempfile.NamedTemporaryFile(dir=directory, delete=False, mode="w", encoding="utf-8") as f:
        json.dump(value, f, ensure_ascii=False)
    os.replace(f.name, path)


def records(root, kind):
    paths = [p for p in folder(root, kind).glob("*.json") if not p.is_symlink() and p.is_file()]
    for p in sorted(paths, key=lambda f: f.stat().st_mtime, reverse=True):
        try:
            if p.stat().st_size > 4_000_000:
                continue
            item = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(item, dict):
                yield item
        except (OSError, ValueError):
            continue


def learn(root, product, draft):
    for page in draft.get("pages", []):
        if not isinstance(page, dict) or not page.get("sketch"):
            continue
        s = sb.validate(page["sketch"])
        a, b = map(int, s["ratio"].split(":"))
        for obj in sb.resolve(s):
            kind, name, _, _, w, h, *model = s["layers"][obj["index"]]
            if kind in ("surface", "prop") and not obj["unknown"]:
                d = obj["detail"]
                if not (d.get("custom") or d.get("art") or d.get("color")):
                    continue
                item = dict(
                    kind=kind,
                    name=name,
                    aspect=round(w * a / h / b, 3),
                    detail={k: v for k, v in d.items() if k in ("art", "custom", "color", "flip", "view")},
                )
                store(root, "props", [kind, name, item["detail"]], item)
            if kind == "product" and model and product and model[0]["label"] != "通用占位":
                view = dict(product=product, aspect=max(0.05, min(20, round(w * a / h / b, 3))), **model[0])
                store(root, "states", [product, model[0]], view)


def remember(root, batch):
    # A library write must never leave an already saved batch in an ambiguous state.
    try:
        for entry in batch.get("series", []):
            if entry.get("draft") and not entry.get("discardedAt"):
                learn(root, batch.get("product"), entry["draft"])
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        logging.getLogger(__name__).warning("分镜库暂未同步，请核对分镜资料和目录权限")


def states(root, product, views):
    seen = {digest(v["shapes"]) for v in views if v.get("shapes")}
    for item in records(root, "states"):
        if item.get("product") != product:
            continue
        try:
            view = sb.check_snapshot(item)
            ratio = item["aspect"]
            uid = digest(view["shapes"])
            if uid in seen or type(ratio) not in (float, int) or not 0.05 <= ratio <= 20:
                continue
            seen.add(uid)
            yield dict(view, id="saved-" + uid, aspect=ratio, level="分镜")
        except (ValueError, KeyError, TypeError):
            continue


def save_pattern(root, product, draft, source):
    pages = [
        dict(role=p.get("patternRole") or p.get("purpose", ""), sketch=sb.validate(p["sketch"]))
        for p in draft.get("pages", [])
        if isinstance(p, dict) and p.get("sketch")
    ]
    if not pages:
        return
    pattern = draft.get("pattern", {})
    entry = dict(
        product=product, name=draft["theme"], pattern=pattern.get("name", ""), pages=pages, source=source
    )
    store(root, "patterns", [product, pages], entry)


def library(root, product):
    props = []
    for item in records(root, "props"):
        try:
            kind, name, aspect = item["kind"], item["name"], item["aspect"]
            if (
                kind not in ("prop", "surface")
                or not isinstance(name, str)
                or not 1 <= len(name) <= 40
                or not 0.001 < aspect <= 100
            ):
                continue
            detail = sb.detail(item["detail"], 0, [[kind, name]], 0)
            props.append(dict(kind=kind, name=name, aspect=aspect, detail=detail))
        except (ValueError, TypeError, KeyError):
            continue
    patterns = []
    for entry in records(root, "patterns"):
        if not isinstance(entry.get("pages"), list) or not isinstance(entry.get("name"), str):
            continue
        try:
            pages = [dict(role=str(p["role"]), sketch=sb.validate(p["sketch"])) for p in entry["pages"]]
            patterns.append(
                dict(
                    name=entry["name"],
                    product=str(entry["product"]),
                    pattern=str(entry["pattern"]),
                    source=str(entry["source"]),
                    pages=pages,
                )
            )
        except (KeyError, ValueError, TypeError):
            continue
    patterns.sort(key=lambda e: e["product"] != product)
    return dict(props=props[:150], patterns=patterns[:50])


def record_feedback(root, series, page, version, action, note):
    item = dict(
        series=series,
        page=page,
        imageVersion=version,
        action=action,
        note=note,
        date=datetime.now(timezone.utc).isoformat(),
    )
    store(root, "reviews", [series, page, version, action, note], item)


def archived(root, entry, n):
    """Only return a real, hash-checked sketch from the corresponding V2 job."""
    base = Path(root) / ".work/v2-production"
    work = Path(entry.get("job", "")).name
    if not re.fullmatch(r"[\w-]{1,100}", work):
        return None
    try:
        record = base / "works" / work / "record.json"
        if not record.resolve().is_relative_to(base.resolve()):
            return None
        data = json.loads(record.read_text(encoding="utf-8"))
        if n == 1:
            result = data["cover"]
        else:
            slot = data["pages"][str(n)]
            result = slot["versions"][slot["active"] - 1]
        directory = Path(result["job"])
        path = directory / "plan.json"
        if not path.resolve().is_relative_to((base / "jobs").resolve()):
            return None
        if result.get("attemptId") is not None:
            journal = directory / "job.json"
            if not journal.resolve().is_relative_to((base / "jobs").resolve()):
                return None
            attempts = json.loads(journal.read_text(encoding="utf-8"))["pages"][0]["attempts"]
            page = next(a["spec"] for a in attempts if a["id"] == result["attemptId"])
        else:
            page = json.loads(path.read_text(encoding="utf-8"))["pages"][0]
        ref = next(r for r in page["references"] if r["role"] == "sketch")
        asset = Path(ref["path"])
        if (
            not asset.resolve().is_relative_to(base.resolve())
            or asset.suffix != ".png"
            or asset.stat().st_size > 5000000
            or hashlib.sha256(asset.read_bytes()).hexdigest() != asset.stem
        ):
            return None
        return asset
    except (KeyError, IndexError, ValueError, TypeError, StopIteration, OSError):
        return None
