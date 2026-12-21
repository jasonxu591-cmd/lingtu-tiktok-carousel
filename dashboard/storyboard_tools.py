"""Offline storyboard catalog, preflight, sheet export and visual review history."""

import argparse
import base64
import json
from pathlib import Path

import storyboard as sb
import storyboard_library as library
import track


def export(draft, directory):
    from PIL import Image, ImageDraw

    tiles = []
    directory.mkdir(parents=True, exist_ok=True)
    report = sb.preflight(draft)
    for i, page in enumerate(draft["pages"], 1):
        if not isinstance(page, dict) or not page.get("sketch"):
            continue
        item = {**page, "scene": draft.get("scene", {})}
        path, directions, _ = sb.compile_page(item, directory / "assets")
        proof = sb.preview(item, clean=True)
        if proof["sha256"] != Path(path).stem:
            raise ValueError("无字预览与提交文件不一致")
        preview = sb.preview(item)
        (directory / f"{i:02d}-preview.png").write_bytes(base64.b64decode(preview["image"].split(",")[1]))
        (directory / f"{i:02d}-clean.png").write_bytes(Path(path).read_bytes())
        with Image.open(directory / f"{i:02d}-preview.png") as source:
            source.thumbnail((360, 480), Image.Resampling.LANCZOS)
            tiles.append((i, source.convert("RGB")))
        report[i - 1].update(page=i, sha256=proof["sha256"], directions=directions)
    if tiles:
        cols = min(3, len(tiles))
        height = max(im.height for _, im in tiles) + 48
        sheet = Image.new(
            "RGB", (cols * 376 + 16, ((len(tiles) + cols - 1) // cols) * height + 16), "#f0f2f6"
        )
        draw = ImageDraw.Draw(sheet)
        for n, (number, im) in enumerate(tiles):
            x, y = 16 + (n % cols) * 376, 16 + (n // cols) * height
            sheet.paste(im, (x + (360 - im.width) // 2, y + (height - 48 - im.height) // 2))
            draw.text(
                (x + 180, y + height - 32),
                f"{number:02d} / {len(draft['pages']):02d}",
                fill="#415066",
                anchor="mm",
                font_size=16,
            )
        sheet.save(directory / "storyboard.png")
    (directory / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["catalog", "check", "reviews", "favorite"])
    parser.add_argument("--product", default="")
    parser.add_argument("--draft", type=Path)
    parser.add_argument("--output-dir", type=Path)
    args = parser.parse_args()
    root = track.PROJECT_ROOT
    if args.action == "catalog":
        data = dict(
            props={k: v[0] for k, v in sb.art.PROPS.items()},
            hands=sb.art.HANDS,
            poses=sb.art.POSES,
            cameras=sb.SHOTS,
            depths=sb.DEPTHS,
            actions=sb.ACTIONS,
        )
        saved = library.library(root, args.product)
        data["savedProps"] = [p["name"] for p in saved["props"]]
        data["patterns"] = [
            dict(name=p["name"], product=p["product"], roles=[v["role"] for v in p["pages"]])
            for p in saved["patterns"]
        ]
        if args.output_dir:
            args.output_dir.mkdir(parents=True, exist_ok=True)
            (args.output_dir / "library.json").write_text(
                json.dumps(saved, ensure_ascii=False), encoding="utf-8"
            )
    elif args.action == "reviews":
        data = list(library.records(root, "reviews"))
        for job in (root / ".work/v2-production/jobs").glob("*/*/*/job.json"):
            if job.is_symlink() or not job.resolve().is_relative_to(root):
                continue
            try:
                body = json.loads(job.read_text(encoding="utf-8"))
                for page in body["pages"]:
                    for attempt in page["attempts"]:
                        review = attempt.get("review", {})
                        if review.get("storyboard") or review.get("decision") == "rework":
                            data.append(
                                dict(
                                    job=str(job.relative_to(root)),
                                    decision=review.get("decision"),
                                    comparison=review.get("storyboard"),
                                    notes=review.get("notes", ""),
                                )
                            )
            except (OSError, ValueError, TypeError, KeyError):
                continue
    else:
        if not args.draft:
            parser.error("请传入 --draft 草案 JSON")
        draft = track.read_draft(args.draft, root, args.product)
        if args.action == "favorite":
            if not args.product:
                parser.error("请指定 --product")
            library.save_pattern(root, args.product, draft, "手动收藏")
            data = dict(name=draft["theme"])
        else:
            data = export(draft, args.output_dir) if args.output_dir else sb.preflight(draft)
            for i, r in enumerate(data, 1):
                print(
                    json.dumps(dict(page=i, errors=r["errors"], warnings=r["warnings"]), ensure_ascii=False)
                )
            return int(any(r["errors"] for r in data))
    print(json.dumps(data, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
