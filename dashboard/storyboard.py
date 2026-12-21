"""Shared sketch contract: center and size are percentages of the page."""

import hashlib
import base64
import importlib.util


import io
import json
import re
import tempfile
from pathlib import Path


# Also loaded by path in the offline V2 worker, outside the dashboard package.
def sibling(name):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).with_name(name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


art = sibling("scene_art")
SHAPES = json.loads((Path(__file__).parent / "web/src/sketchShapes.json").read_text(encoding="utf-8"))


ANCHORS = ("颈部", "手持", "头部", "狗背", "上身", "平放")
POLYGON = re.compile(r"#[0-9a-fA-F]{6}(?: (?:100|[0-9]{1,2}),(?:100|[0-9]{1,2})){3,64}")


def check_snapshot(data):
    if not isinstance(data, dict):
        raise ValueError("产品模型格式错误")
    label, shapes = data.get("label"), data.get("shapes")
    if (
        not isinstance(label, str)
        or not 0 < len(label) <= 80
        or not label.isprintable()
        or not isinstance(shapes, list)
        or not 1 <= len(shapes) <= 256
        or any(not isinstance(s, str) or not POLYGON.fullmatch(s) for s in shapes)
        or data.get("anchor") not in ANCHORS
    ):
        raise ValueError("请检查产品模型的名称、轮廓和使用位置")
    return dict(label=label, shapes=shapes, anchor=data["anchor"])


def validate(sketch):
    if not isinstance(sketch, dict) or sketch.get("ratio") not in ("9:16", "3:4", "2:3", "4:5", "1:1"):
        raise ValueError("草图画幅无效")
    layers = sketch.get("layers")
    if not isinstance(layers, list) or not 1 <= len(layers) <= 24:
        raise ValueError("每页草图需有 1 至 24 个图层")
    clean = []
    for layer in layers:
        if not isinstance(layer, list) or len(layer) not in (6, 7):
            raise ValueError("草图图层需填写类型、名称、中心和宽高")
        kind, name, x, y, w, h = layer[:6]
        if (
            not isinstance(kind, str)
            or kind not in SHAPES
            or not isinstance(name, str)
            or not 1 <= len(name.strip()) <= 40
        ):
            raise ValueError("草图图层类型或名称无效")
        if not all(type(n) in (float, int) and 0 <= n <= 100 for n in (x, y, w, h)) or min(w, h) < 2:
            raise ValueError("图层位置须在画布内，宽高为 2 至 100")
        if len(layer) == 7 and kind != "product":
            raise ValueError("只有商品层可以附带产品模型")
        clean.append(
            [kind, name.strip(), x, y, w, h] + ([check_snapshot(layer[6])] if len(layer) == 7 else [])
        )
    box = sketch.get("textBox")
    if not (
        isinstance(box, list)
        and len(box) == 4
        and all(type(n) in (int, float) and 0 <= n <= 100 for n in box)
        and min(box[2:]) >= 2
        and box[0] + box[2] <= 100.00001
        and box[1] + box[3] <= 100.00001
    ):
        raise ValueError("请将文案框完整放在画布内")
    result = {"ratio": sketch["ratio"], "layers": clean, "textBox": box}
    if "camera" in sketch:
        result["camera"] = choice(sketch["camera"], SHOTS, "机位")
    panels = sketch.get("panels", [])
    if not isinstance(panels, list) or len(panels) > 9:
        raise ValueError("分格最多 9 格")
    for j, panel in enumerate(panels):
        if not isinstance(panel, list) or len(panel) != 5 or not valid_box(panel[:4]):
            raise ValueError("请检查分格范围")
        choice(panel[4], SHOTS, "分格机位")
        if any(overlap(panel, other) > 0.0001 for other in panels[:j]):
            raise ValueError("分格不能重叠")
    if panels:
        result["panels"] = panels
    if "details" in sketch:
        details = sketch["details"]
        if not isinstance(details, list) or len(details) != len(clean):
            raise ValueError("图层属性须与图层逐一对应")
        result["details"] = [detail(d, i, clean, len(panels)) for i, d in enumerate(details)]
    return result


SHOTS = ["平视", "第一人称", "俯拍", "低机位", "特写", "微距", "广角全景"]
DEPTHS = ["背景", "远景", "中景", "前景"]
ACTIONS = [
    "佩戴",
    "手持",
    "穿戴",
    "覆盖",
    "拆包",
    "组装",
    "使用",
    "伸向",
    "抓住",
    "托举",
    "按压",
    "拉动",
    "捏住",
    "打开",
    "指向",
]


def choice(value, options, label):
    if not isinstance(value, str) or value not in options:
        raise ValueError(f"请检查{label}")
    return value


def valid_box(b):
    return (
        all(type(x) in (int, float) and 0 <= x <= 100 for x in b)
        and min(b[2:]) >= 2
        and b[0] + b[2] <= 100.00001
        and b[1] + b[3] <= 100.00001
    )


def overlap(a, b):
    return max(0, min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0])) * max(
        0, min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1])
    )


def detail(d, i, layers, count):
    if not isinstance(d, dict) or set(d) - {
        "art",
        "flip",
        "color",
        "panel",
        "depth",
        "action",
        "target",
        "locked",
        "custom",
        "view",
    }:
        raise ValueError("图层属性无效")
    kind = layers[i][0]
    if "art" in d:
        choices = {"prop": art.PROPS, "surface": art.PROPS, "hand": art.HANDS, "person": art.POSES}.get(
            kind, ()
        )
        choice(d["art"], choices, "图形或姿态")
    for key in ("flip", "locked"):
        if key in d and type(d[key]) is not bool:
            raise ValueError("翻转与锁定应使用布尔值")
    if "color" in d and (not isinstance(d["color"], str) or not re.fullmatch("#[0-9a-fA-F]{6}", d["color"])):
        raise ValueError("图层颜色无效")
    if "depth" in d:
        choice(d["depth"], DEPTHS, "景深")
    if "view" in d:
        choice(d["view"], ["正面", "侧面", "俯视"], "道具视角")
    if "panel" in d and (type(d["panel"]) is not int or not 1 <= d["panel"] <= count):
        raise ValueError("请检查分格编号")
    if "action" in d:
        choice(d["action"], ACTIONS, "交互动作")
    if "target" in d and (
        "action" not in d
        or type(d["target"]) is not int
        or not 1 <= d["target"] <= len(layers)
        or d["target"] == i + 1
    ):
        raise ValueError("请选择其他图层作为交互对象并指定动作")
    if "custom" in d:
        if kind not in ("prop", "surface") or "art" in d:
            raise ValueError("自定义轮廓只能用于道具与环境")
        check_snapshot(dict(shapes=d["custom"], anchor="平放", label="道具"))
    return d


def scene(data):
    if (
        not isinstance(data, dict)
        or set(data) - {"room", "light", "cast", "wardrobe", "product", "props"}
        or any(not isinstance(v, str) or len(v) > 500 for v in data.values())
    ):
        raise ValueError("请检查系列设定，每项不超过 500 字")
    return {k: v.strip() for k, v in data.items() if v.strip()}


def saved_pages(root, work, candidate=None):
    batch, _, _ = work.rpartition("-")
    folder = root / ".dashboard/batches"
    primary = folder / (batch + ".json")
    expected = Path(".work/v2-production") / ("jobs/covers" if candidate else "works") / work
    if candidate:
        expected /= candidate
    for path in [primary] if batch and primary.is_file() else folder.glob("*.json"):
        if path.is_symlink():
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            if path == primary:
                raise
            continue
        for item in data.get("series", []):
            binding = item.get("coverJob" if candidate else "job")
            if (
                not binding
                or item.get("discardedAt")
                or (root / binding).resolve() != (root / expected).resolve()
            ):
                continue
            draft = item.get("draft") or {}
            return [
                dict(p, scene=draft["scene"]) if draft.get("scene") and isinstance(p, dict) else p
                for p in draft.get("pages", [])
            ]
    return []


def saved_page(root, work, number, candidate):
    pages = saved_pages(root, work, candidate)
    if number <= len(pages):
        page = pages[number - 1]
        if isinstance(page, dict) and "sketch" in page:
            return page


def bounds(layer):
    _, _, x, y, w, h, *_ = layer
    return [x - w / 2, y - h / 2, w, h]


def resolve(sketch):
    layers = sketch["layers"]
    details = sketch.get("details", [{} for _ in layers])
    panels = sketch.get("panels", [])
    objects = []
    for i, (layer, d) in enumerate(zip(layers, details)):
        kind, name, x, y, w, h, *model = layer
        key = d.get("art") or art.detect(kind, name)
        # Explicit snapshots are authoritative, including custom Blender views.
        shapes = (
            model[0]["shapes"]
            if model
            else d.get("custom") or art.illustration(kind, key, name, d.get("color"))
        )
        unknown = not shapes and kind in ("prop", "product", "surface")
        if not shapes:
            shapes = SHAPES[kind]
        number = d.get("panel") or next(
            (j + 1 for j, (l, t, pw, ph, _) in enumerate(panels) if l <= x <= l + pw and t <= y <= t + ph),
            None,
        )
        depth = d.get("depth", "中景")
        flip = d.get("flip", "向左" in name)
        if key == "wind" and "flip" not in d:
            flip = any(
                v[0] == "prop"
                and art.detect(v[0], v[1]) in ("grille", "fan")
                and abs(v[3] - y) < v[5] / 2
                and v[2] > x
                for v in layers
            )
        shot = panels[number - 1][4] if number else sketch.get("camera", "平视")
        objects.append(
            dict(
                index=i,
                shapes=shapes,
                art=key,
                flip=flip,
                unknown=unknown,
                panel=number,
                depth=depth,
                shot=shot,
                box=bounds(layer),
                detail=d,
            )
        )
    return sorted(objects, key=lambda o: DEPTHS.index(o["depth"]))


def points(obj, shape):
    """Perspective of the local plane. Its bounding box stays user-controlled."""
    d = obj["detail"]
    view = d.get("view")
    for point in shape.split()[1:]:
        x, y = map(int, point.split(","))
        if view == "侧面":
            y = 50 + (y - 50) * (0.72 + 0.0028 * x)
        elif view == "俯视" or (
            not view and obj["shot"] == "俯拍" and obj["art"] in ("table", "bed", "rug", "book")
        ):
            x = 50 + (x - 50) * (0.78 + 0.0022 * y)
        elif (
            not view and obj["shot"] == "低机位" and obj["art"] in ("door", "window", "person", "tree", "fan")
        ):
            x = 50 + (x - 50) * (0.74 + 0.0026 * y)
        yield (100 - x if obj["flip"] else x), y


def paint(sketch, objects):
    from PIL import Image, ImageDraw

    a, b = map(int, sketch["ratio"].split(":"))
    size = (round(960 * a / b), 960)
    width, height = [v * 2 for v in size]
    image = Image.new("RGB", (width, height), "#f7f3e9")
    panels = sketch.get("panels", [])
    canvas = ImageDraw.Draw(image)
    for obj in objects:
        x, y, w, h = obj["box"]
        if obj["panel"]:
            l, t, pw, ph, _ = panels[obj["panel"] - 1]
            crop = (
                round(l * width / 100),
                round(t * height / 100),
                round((l + pw) * width / 100),
                round((t + ph) * height / 100),
            )
            tile = image.crop(crop)
            draw = ImageDraw.Draw(tile)
            ox, oy = crop[:2]
        else:
            draw = canvas
            ox = oy = 0
        for shape in obj["shapes"]:
            polygon = [
                (round((x + w * u / 100) * width / 100) - ox, round((y + h * v / 100) * height / 100) - oy)
                for u, v in points(obj, shape)
            ]
            color = shape.split()[0]
            edge = None if obj["art"] in ("sky", "wall", "floor", "grass") else "#344755"
            draw.polygon(polygon, fill=color, outline=edge, width=1 if obj["art"] in ("fan", "grille") else 3)
        if obj["panel"]:
            image.paste(tile, crop)
    for l, t, w, h, _ in panels:
        canvas.rectangle(
            (
                round(l * width / 100),
                round(t * height / 100),
                round((l + w) * width / 100) - 1,
                round((t + h) * height / 100) - 1,
            ),
            outline="#fffdf8",
            width=4,
        )
    return image.resize(size, Image.Resampling.LANCZOS)


def directions(page, sketch, objects):
    layers = sketch["layers"]
    kinds = {v[0] for v in layers}
    settings = scene(page.get("scene", {}))
    parts = [
        "最终构图以无字草图为准。人物动作和商品外观按实拍与本页设定重绘，不照搬色块、线条。",
        "以下位置覆盖原方案和其他参考的站位与比例，从左上角起按画幅百分比计算。",
    ]
    for k, label in {
        "room": "场景",
        "light": "光线",
        "cast": "选角",
        "wardrobe": "服装",
        "product": "商品",
        "props": "固定道具",
    }.items():
        if k in ("cast", "wardrobe") and not kinds.intersection(("person", "portrait", "hand")):
            continue
        if k == "product" and not kinds.intersection(
            ("product", "cup", "hood", "cross", "case", "vest", "bag")
        ):
            continue
        if settings.get(k):
            parts.append(f"系列{label}（限本页出镜内容）：{settings[k]}。")
    if sketch.get("camera"):
        parts.append("机位：" + sketch["camera"] + "。")
    for j, (l, t, w, h, shot) in enumerate(sketch.get("panels", []), 1):
        parts.append(f"第{j}格 {shot}，左{l}%顶{t}%宽{w}%高{h}%，各格独立取景。")
    for obj in objects:
        d = obj["detail"]
        kind, name, x, y, w, h, *model = layers[obj["index"]]
        if model:
            parts.append(f"商品视图为{model[0]['label']}，颜色和结构按实拍核对。")
        label = (
            art.HANDS.get(obj["art"])
            if kind == "hand"
            else art.POSES.get(obj["art"])
            if kind == "person"
            else None
        )
        if kind in ("prop", "surface") and d.get("art"):
            label = art.PROPS[d["art"]][0]
        attrs = [
            f"第{obj['panel']}格" if obj["panel"] else "",
            d.get("depth"),
            d.get("view"),
            label,
            d.get("color"),
            "镜像朝向" if obj["flip"] else "",
            d.get("action", "") + (layers[d["target"] - 1][1] if d.get("target") else ""),
        ]
        qualifiers = " ".join(filter(None, attrs))
        prefix = f"【{qualifiers}】" if qualifiers else ""
        parts.append(f"{prefix}{name}中心({x}%,{y}%)，宽{w}%高{h}%。")
    if page["copy"] != "无":
        x, y, w, h = sketch["textBox"]
        parts.append(f"左{x}%顶{y}%宽{w}%高{h}%区域预留排字空间，不画字幕。")
    return " ".join(parts)


def png(image):
    buffer = io.BytesIO()
    image.save(buffer, format="PNG", compress_level=2)
    return buffer.getvalue()


def compile_page(page, directory):
    sketch = validate(page["sketch"])
    objects = resolve(sketch)
    content = png(paint(sketch, objects))
    digest = hashlib.sha256(content).hexdigest()
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{digest}.png"
    if not path.exists():
        with tempfile.NamedTemporaryFile(dir=directory, delete=False) as stream:
            stream.write(content)
        Path(stream.name).replace(path)
    if path.read_bytes() != content:
        raise ValueError("草图参考文件已变化，请检查原档案")
    return str(path), directions(page, sketch, objects), sketch


def font_for(text):
    folder = Path(__file__).resolve().parents[1] / ".dashboard/fonts"
    local = folder / ("NotoSansSC.ttf" if re.search("[\u3000-\u9fff]", text) else "NotoSans.ttf")
    for candidate in (
        local,
        Path("/System/Library/Fonts/Supplemental/Arial Bold.ttf"),
        Path("C:/Windows/Fonts/arialbd.ttf"),
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
    ):
        if candidate.is_file():
            return str(candidate), candidate == local
    raise ValueError("未找到分镜字体，请在工作台准备 NotoSans 字体")


def fit_caption(text, box, size):
    """Same line breaks, font, stroke and pixel rounding as the local JPG composer."""
    from PIL import ImageFont, ImageDraw, Image

    if not isinstance(text, str) or len(text) > 2000 or not text.strip() or "\t" in text:
        raise ValueError("请填写有效文案，最多 2000 字")
    font_path, variable = font_for(text)
    x, y, w, h = [v / 100 for v in box]
    width, height = size
    left, top = round(width * x), round(height * y)
    limit = round(width * (x + w)) - left
    maxh = round(height * (y + h)) - top
    draw = ImageDraw.Draw(Image.new("L", (1, 1)))
    lo, hi = 2, round(width * 0.081)
    best = None
    while lo <= hi:
        px = (lo + hi) // 2
        font = ImageFont.truetype(font_path, px)
        if variable:
            font.set_variation_by_axes(
                [750 if a["name"] == b"Weight" else a["default"] for a in font.get_variation_axes()]
            )
        stroke = min(px // 4, max(1, round(px * 0.062)))
        lines = []
        for row in text.split("\n"):
            line = ""
            for word in re.findall(r"[\u3000-\u9fff]|[^\s\u3000-\u9fff]+| +", row):
                if line and not word.isspace() and font.getlength(line + word) > limit - 2 * stroke:
                    lines.append(line.rstrip())
                    line = ""
                line += word
            lines.append(line.rstrip())
        wrapped = "\n".join(lines)
        attrs = dict(font=font, align="center", spacing=round(px * 0.2), stroke_width=stroke)
        x0, y0, x1, y1 = draw.multiline_textbbox((0, 0), wrapped, **attrs)
        if x1 - x0 <= limit and y1 - y0 <= maxh:
            opts = dict(
                text=wrapped,
                box=[x, y, w, h],
                align="center",
                font=font_path,
                size=px,
                strokeWidth=stroke,
                strokeColor="#17212b",
                color="#ffffff",
            )
            if variable:
                opts["fontWeight"] = 750
            best = (opts, (left + (limit - x1 + x0) // 2 - x0, top - y0), attrs)
            lo = px + 1
        else:
            hi = px - 1
    if not best:
        raise ValueError("文案框太小，无法容纳文字")
    return best


def checks(page, sketch, objects):
    errors = []
    warnings = []
    layers = sketch["layers"]
    box = sketch["textBox"]
    by_index = {obj["index"]: obj for obj in objects}
    occupied = set()
    for obj in objects:
        i = obj["index"]
        layer = layers[i]
        kind, name = layer[:2]
        rect = obj["box"]
        d = obj["detail"]
        if name == "待替换商品":
            errors.append("套用跨商品构图后，请先替换为本品视图")
        if d.get("action") and not d.get("target"):
            warnings.append(name + " 请核对交互对象")
        if obj["unknown"] or (len(layer) == 7 and layer[6]["label"] == "通用占位"):
            warnings.append(name + " 仍为占位图，请补充轮廓或视图")
        if (
            page.get("copy", "无") != "无"
            and kind != "surface"
            and overlap(rect, box) > 0.15 * min(rect[2] * rect[3], box[2] * box[3])
        ):
            warnings.append("文字框与" + name + "重叠")
        if obj["panel"]:
            occupied.add(obj["panel"])
            if not overlap(rect, sketch["panels"][obj["panel"] - 1]):
                errors.append(name + " 完全在所属分格外")
        elif sketch.get("panels") and kind != "surface":
            warnings.append(name + " 未落在任何分格中")
        if not overlap(rect, [0, 0, 100, 100]):
            errors.append(name + " 不在画面内")
        elif overlap(rect, [0, 0, 100, 100]) < rect[2] * rect[3] * 0.75:
            warnings.append(name + " 超过四分之一在画面外")
        if d.get("target"):
            target = by_index[d["target"] - 1]
            other = target["box"]
            if obj["panel"] != target["panel"]:
                errors.append(name + " 与交互对象不在同一格")
            elif d["action"] not in ("伸向", "指向"):
                # Test foreground silhouettes rather than just touching rectangles.
                from PIL import Image, ImageDraw, ImageChops, ImageFilter

                def mask(item):
                    mask = Image.new("L", (300, 300))
                    draw = ImageDraw.Draw(mask)
                    x, y, w, h = item["box"]
                    for shape in item["shapes"]:
                        draw.polygon(
                            [
                                (round(3 * (x + w * u / 100)), round(3 * (y + h * v / 100)))
                                for u, v in points(item, shape)
                            ],
                            fill=255,
                        )
                    return mask

                if not ImageChops.multiply(
                    mask(obj).filter(ImageFilter.MaxFilter(5)), mask(target)
                ).getbbox():
                    errors.append(name + " 未触及" + layers[target["index"]][1] + "，请移动图层或修改动作")
            elif d["action"] == "伸向" and overlap(rect, other) > 0:
                warnings.append("请检查" + name + " 与目标之间是否仍有间隙")
    for j in range(len(sketch.get("panels", []))):
        if j + 1 not in occupied:
            warnings.append(f"第 {j + 1} 格为空")
    if page.get("copy", "无") != "无" and (
        box[0] < 4 or box[0] + box[2] > 94 or box[1] < 4 or box[1] + box[3] > 85
    ):
        warnings.append("文案靠近手机界面遮挡区")
    return dict(errors=errors, warnings=warnings)


def preflight(draft):
    pages = draft["pages"]
    results = []
    for j, page in enumerate(pages):
        if not isinstance(page, dict) or not page.get("sketch"):
            results.append(dict(errors=[], warnings=["文字稿，无可视化分镜"]))
            continue
        sketch = validate(page["sketch"])
        result = checks(page, sketch, resolve(sketch))
        if j and isinstance(pages[j - 1], dict) and sketch == pages[j - 1].get("sketch"):
            result["warnings"].append("与上一页构图相同，请核对新增动作或信息")
        if page["copy"] != "无":
            try:
                a, b = map(int, sketch["ratio"].split(":"))
                block = fit_caption(page["copy"], sketch["textBox"], (round(960 * a / b), 960))[0]
                if block["size"] < 960 * a / b * 0.034:
                    result["warnings"].append("缩略图文字偏小，建议精简或扩大文字框")
            except ValueError as e:
                result["warnings"].append(str(e))
        human = {"hand", "person", "portrait"}
        if not any(v[0] in human for v in sketch["layers"]):
            for dep in page.get("dependsOn", []):
                prior = pages[dep - 1]
                if (
                    dep not in page.get("waitOnly", [])
                    and isinstance(prior, dict)
                    and any(v[0] in human for v in prior.get("sketch", {}).get("layers", []))
                ):
                    result["errors"].append(f"无人页不能引用第 {dep} 页的人物，请改为仅等待验收")
        results.append(result)
    return results


def preview(page, clean=False, thumb=False):
    from PIL import ImageDraw, Image

    sketch = validate(page["sketch"])
    objects = resolve(sketch)
    image = paint(sketch, objects)
    result = checks(page, sketch, objects)
    result["order"] = [o["index"] for o in objects]
    result["labels"] = [o["index"] for o in objects if o["unknown"]]
    result["arrows"] = [dict(box=o["box"], flip=o["flip"]) for o in objects if o["art"] == "wind"]
    result["keys"] = {str(o["index"]): o["art"] for o in objects}
    if not clean:
        draw = ImageDraw.Draw(image)
        for arrow in result["arrows"]:
            x, y, w, h = arrow["box"]
            l = round(image.width * (x + 0.12 * w) / 100)
            r = round(image.width * (x + 0.95 * w) / 100)
            if arrow["flip"]:
                l, r = r, l
            v = max(10, round(image.height * y / 100) - 10)
            tail = r + (10 if arrow["flip"] else -10)
            draw.line([(l, v), (r, v)], fill="#355870", width=3)
            draw.line([(tail, v - 7), (r, v), (tail, v + 7)], fill="#355870", width=3)
    if not clean and page["copy"] != "无":
        try:
            block, xy, attrs = fit_caption(page["copy"], sketch["textBox"], image.size)
            ImageDraw.Draw(image).multiline_text(
                xy, block["text"], fill=block["color"], stroke_fill=block["strokeColor"], **attrs
            )
            if block["size"] < image.width * 0.034:
                result["warnings"].append("缩略图文字偏小，建议精简或扩大文字框")
        except ValueError as e:
            result["warnings"].append(str(e))
    if thumb and not clean:
        image.thumbnail((224, 320), Image.Resampling.LANCZOS)
    content = png(image)
    return dict(
        result,
        image="data:image/png;base64," + base64.b64encode(content).decode("ascii"),
        sha256=hashlib.sha256(content).hexdigest(),
    )
