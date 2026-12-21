"""Portable polygon illustrations. Coordinates are local to the layer (0–100).
Every recipe produces the same inert polygon format as a product snapshot.
"""

import math
import re

INK = "#304453"
SNOW = "#fffaf0"
WOOD = "#c58a55"
OAK = "#805339"
BLUE = "#7fb4d9"
RED = "#de5141"
SILVER = "#d6dee7"
SKIN = "#d59569"


class Art(list):
    def poly(self, fill, *coords):
        points = zip(coords[::2], coords[1::2])
        self.append(
            fill
            + " "
            + " ".join(f"{max(0, min(100, round(x)))},{max(0, min(100, round(y)))}" for x, y in points)
        )

    def box(self, fill, x, y, w, h, r=0):
        r = min(r, w / 2, h / 2)
        if not r:
            self.poly(fill, x, y, x + w, y, x + w, y + h, x, y + h)
            return
        pts = []
        for i, (u, v) in enumerate(
            [(x + w - r, y + r), (x + w - r, y + h - r), (x + r, y + h - r), (x + r, y + r)]
        ):
            for j in range(5):
                a = (i - 1 + j / 4) * math.pi / 2
                pts.extend([u + r * math.cos(a), v + r * math.sin(a)])
        self.poly(fill, *pts)

    def oval(self, fill, x, y, rx, ry=None):
        pts = []
        for i in range(28):
            a = math.tau * i / 28
            pts.extend([x + rx * math.cos(a), y + (ry or rx) * math.sin(a)])
        self.poly(fill, *pts)

    def bar(self, fill, x, y, u, v, w):
        scale = w / (2 * max(1, math.hypot(u - x, v - y)))
        a, b = (v - y) * scale, (x - u) * scale
        self.poly(fill, x + a, y + b, u + a, v + b, u - a, v - b, x - a, y - b)


# Label, aliases and default aspect. Specific matches precede general ones.
PROPS = {
    "remote": ("遥控器", "遥控器|遥控板", 0.49),
    "grille": ("扇网特写", "扇网罩|风扇特写|扇叶特写", 0.82),
    "wind": ("飘带", "纸带|风向|气流|飘带", 2.6),
    "fan": ("风扇", "风扇|电扇|红扇|台扇", 0.85),
    "chairBack": ("椅背", "椅背", 1.5),
    "chair": ("折椅", "椅|座位", 0.75),
    "stool": ("木凳", "凳", 0.9),
    "lamp": ("台灯", "台灯|床头灯|落地灯", 0.65),
    "nightstand": ("床头柜", "床头柜|抽屉柜", 1.1),
    "pillow": ("枕头", "枕|抱垫", 1.65),
    "bed": ("床", "床尾|床垫|床架|单人床|双人床|大床|^床$", 1.48),
    "ac": ("空调", "空调|冷气", 3),
    "sofa": ("沙发", "沙发", 1.85),
    "rug": ("地毯", "地毯|脚垫", 2),
    "tv": ("电视", "电视|显示器", 1.6),
    "table": ("木桌", "书桌|茶几|餐桌|木桌|桌子", 1.65),
    "phone": ("手机", "手机|电话", 0.52),
    "laptop": ("电脑", "电脑|笔记本电脑", 1.35),
    "cup": ("水杯", "水杯|杯子|马克杯", 0.95),
    "book": ("书本", "书本|绘本|书籍|杂志|^书$", 1.5),
    "package": ("包装盒", "纸箱|包装盒|礼盒|快递盒", 1.15),
    "car": ("汽车", "汽车|轿车|小车", 1.73),
    "tree": ("树木", "树木|大树|松树|树冠", 0.73),
    "street": ("街道", "公路|街道|马路", 1.6),
    "bench": ("长椅", "长凳|长椅", 1.9),
    "kennel": ("狗窝", "狗窝|犬舍", 1.13),
    "bowl": ("食盆", "食盆|狗碗|水碗|饭碗", 2),
    "leash": ("牵引绳", "牵引绳|狗绳", 1),
    "bone": ("宠物玩具", "宠物玩具|骨头", 2),
    "toybox": ("玩具箱", "玩具箱|收纳箱", 1.4),
    "blocks": ("积木", "积木|拼装块", 1.1),
    "bag": ("书包", "书包|背包", 0.82),
    "window": ("窗户", "窗户|窗框|窗子", 1.1),
    "door": ("门", "房门|木门|大门|^门$", 0.52),
    "grass": ("草地", "草地|草坪", 2),
    "sky": ("天空", "天空|蓝天", 2),
    "wall": ("墙面", "墙|背景", 2),
    "floor": ("地板", "木面|桌面|水泥|地面|地板|木纹", 2),
}
HANDS = {
    "reach": "伸手",
    "grip": "抓握",
    "pinch": "捏住",
    "hold": "托举",
    "point": "指向",
    "press": "按压",
    "pull": "拉动",
    "open": "打开",
    "pair": "双手展示",
}
POSES = {
    "stand": "站立",
    "sit": "坐下",
    "lie": "躺卧",
    "side": "侧卧",
    "bend": "弯腰",
    "squat": "蹲下",
    "run": "奔跑",
    "back": "背对镜头",
}
QUILTS = {
    "spread": ("展开", 1.35),
    "heap": ("堆在床尾", 3.1),
    "fold": ("折叠", 1.55),
    "lift": ("局部掀起", 1.2),
    "pull": ("手持拉起", 1.3),
    "cover": ("覆盖身体", 1.22),
    "hang": ("自然垂落", 0.9),
}


def prop(key, color=None):
    d = Art()
    c = color or BLUE
    if key in ("fan", "grille"):
        c = color or RED
        if key == "fan":
            d.box(c, 3, 25, 57, 23, 8)
            for x in (9, 15, 21):
                d.bar(OAK, x, 31, x, 42, 2)
            d.poly(c, 36, 45, 52, 46, 58, 85, 79, 90, 82, 98, 10, 98, 13, 90, 32, 85)
            d.box(SNOW, 30, 90, 32, 3, 1)
        x, y, w, h = (64, 37, 35, 36) if key == "fan" else (50, 50, 49, 49)
        d.oval(c, x, y, w, h)
        d.oval("#683335", x, y, w - 3, h - 3)
        for i in range(3):
            a = i * math.tau / 3
            points = []
            for u, v in [
                (0, 0),
                (-0.39, -0.32),
                (-0.44, -0.53),
                (-0.34, -0.71),
                (-0.05, -0.8),
                (0.26, -0.65),
                (0.32, -0.4),
                (0.17, -0.1),
            ]:
                points.extend(
                    [x + w * (math.cos(a) * u - math.sin(a) * v), y + h * (math.sin(a) * u + math.cos(a) * v)]
                )
            d.poly(c, *points)
        for i in range(8):
            a = math.pi * i / 8
            u, v = (w - 3) * math.cos(a), (h - 3) * math.sin(a)
            d.bar("#eec9a2", x - u, y - v, x + u, y + v, 1.4)
        d.oval(c, x, y, 9)
        d.oval("#ffdeaa", x, y, 4)
    elif key == "wind":
        for y in (20, 60):
            d.poly(
                SNOW, 0, y, 20, y - 10, 60, y + 10, 97, y - 2, 99, y + 15, 62, y + 30, 20, y + 8, 0, y + 16
            )
    elif key == "remote":
        d.box(color or SNOW, 5, 1, 90, 98, 10)
        d.box("#799398", 17, 10, 66, 24, 4)
        for x in (24, 50, 76):
            d.oval("#ff6539", x, 46, 7, 4)
        for y in (60, 73, 86):
            for x in (16, 57):
                d.box(INK, x, y, 26, 5, 2)
    elif key in ("chair", "bench", "stool", "table"):
        if key == "chair":
            for x in (6, 57):
                d.bar(SNOW, x, 97, x + 38, 22, 5)
                d.bar(SNOW, x + 6, 51, x + 35, 94, 5)
            d.poly(color or SNOW, 42, 27, 50, 5, 57, 2, 94, 5, 98, 10, 91, 33)
            d.poly("#c5b79e", 6, 52, 87, 48, 87, 54, 62, 65, 6, 58)
            d.poly(color or SNOW, 6, 52, 37, 43, 87, 48, 62, 60)
        else:
            top = 48 if key == "bench" else 12
            for x in (15, 85):
                d.bar(OAK, x, top, 50 + (x - 50) * 1.23, 98, 8)
                d.bar(OAK, x, top, 50 + (x - 50) * 0.55, 81, 6)
            if key == "bench":
                for y in (3, 22):
                    d.box(WOOD, 4, y, 92, 16, 3)
            if key == "stool":
                d.bar(OAK, 10, 66, 90, 66, 6)
            d.box(OAK, 1, top, 98, 13, 6)
            d.box(color or "#efbe86", 1, top - 10, 98, 17, 8 if key == "stool" else 2)
    elif key == "pillow":
        d.poly(
            color or SNOW,
            2,
            4,
            24,
            10,
            48,
            3,
            76,
            7,
            97,
            2,
            93,
            36,
            98,
            64,
            96,
            97,
            71,
            90,
            42,
            97,
            24,
            92,
            1,
            98,
            6,
            65,
            2,
            34,
        )
        d.poly("#d9d6ce", 6, 65, 21, 84, 58, 86, 88, 80, 93, 54, 96, 97, 72, 90, 42, 97, 24, 92, 1, 98)
        d.poly("#e6e0d8", 3, 5, 23, 27, 9, 21)
        d.poly("#e6e0d8", 96, 3, 89, 22, 78, 30)
    elif key in ("chairBack", "rug"):
        d.box(color or ("#ddac82" if key == "rug" else SNOW), 1, 2, 98, 96, 13)
        d.box(color or ("#efcd9e" if key == "rug" else "#f5ebdb"), 7, 9, 86, 82, 10)
    elif key == "bed":
        d.box(OAK, 2, 31, 96, 67, 3)
        d.box(color or SNOW, 1, 3, 98, 87, 7)
        d.poly("#e2dcd5", 2, 79, 98, 79, 98, 87, 93, 90, 7, 90, 2, 87)
    elif key == "lamp":
        d.bar(INK, 50, 34, 50, 95, 6)
        d.oval(OAK, 50, 94, 40, 5)
        d.poly(color or "#ffcb70", 21, 4, 79, 4, 98, 44, 2, 44)
        d.oval("#fff0a7", 50, 44, 46, 5)
    elif key == "nightstand":
        d.box(OAK, 4, 5, 92, 93, 3)
        d.box(color or WOOD, 1, 1, 98, 11, 2)
        for y in (15, 54):
            d.box("#e5bb88", 8, y, 84, 36, 2)
            d.oval(INK, 50, y + 14, 4)
    elif key == "ac":
        d.box(color or SNOW, 1, 3, 98, 92, 9)
        d.box(INK, 7, 68, 86, 20, 4)
        d.box("#a9bec7", 8, 74, 84, 7)
        d.oval("#49ac9b", 87, 38, 3, 7)
    elif key == "sofa":
        d.box(INK, 8, 77, 84, 22)
        for x in (7, 51):
            d.box(c, x, 4, 43, 58, 8)
            d.box(c, x, 51, 43, 34, 6)
        for x in (1, 83):
            d.box(c, x, 35, 16, 55, 6)
    elif key in ("tv", "laptop", "phone"):
        if key == "tv":
            d.box(INK, 44, 72, 12, 24)
            d.box(INK, 29, 94, 42, 5)
        if key == "laptop":
            d.poly("#a7b9c2", 8, 69, 92, 69, 100, 98, 0, 98)
            d.box(INK, 19, 76, 62, 9)
        h = 98 if key == "phone" else 74
        d.box(INK, 5, 1, 90, h, 7)
        d.box(c, 10, 6, 80, h - 12, 4)
        d.poly("#c9e6f6", 12, 9, 67, 9, 12, h - 12)
        if key == "phone":
            d.box(INK, 37, 4, 26, 6, 3)
    elif key == "cup":
        d.oval(color or "#f4bd72", 76, 44, 23, 26)
        d.oval(SNOW, 76, 44, 13, 15)
        d.box(color or "#f4bd72", 2, 10, 72, 87, 11)
        d.oval(SNOW, 38, 11, 36, 10)
        d.oval(OAK, 38, 12, 31, 6)
    elif key == "book":
        d.box(c, 1, 10, 98, 87, 3)
        for x in (2, 50):
            d.box(SNOW, x, 3, 48, 85, 5)
            for y in (24, 38, 52, 66):
                d.bar("#a6a59d", x + 8, y, x + 38, y, 2)
    elif key in ("package", "toybox"):
        if key == "toybox":
            for x, f in [(20, RED), (48, BLUE), (76, "#fbc967")]:
                d.oval(f, x, 25, 20)
        d.box(color or "#ecb977", 6, 29, 88, 69, 2)
        d.box(color or WOOD, 1, 20, 98, 18, 3)
        d.box(
            RED if key == "package" else SNOW,
            41,
            20 if key == "package" else 51,
            18,
            78 if key == "package" else 12,
        )
    elif key == "car":
        d.poly(c, 1, 78, 2, 43, 20, 37, 34, 6, 69, 6, 83, 39, 98, 47, 99, 80)
        d.poly(SNOW, 25, 37, 36, 11, 65, 11, 78, 37)
        d.bar(INK, 51, 10, 51, 37, 3)
        for x in (23, 77):
            d.oval(INK, x, 79, 12, 20)
            d.oval(SNOW, x, 79, 6, 10)
    elif key == "tree":
        d.bar(OAK, 50, 25, 50, 98, 14)
        for x, y in [(30, 46), (70, 46), (50, 24)]:
            d.oval(color or "#6da47b", x, y, 29, 23)
    elif key == "street":
        d.poly(color or "#74848d", 42, 0, 58, 0, 100, 100, 0, 100)
        for y in (10, 40, 75):
            d.bar(SNOW, 50, y, 50, y + 15, 3)
    elif key == "kennel":
        d.box(WOOD, 10, 40, 80, 58)
        d.poly(color or RED, 1, 42, 50, 1, 99, 42, 94, 50, 50, 13, 6, 50)
        d.box(INK, 30, 46, 40, 52, 15)
        d.box(INK, 30, 74, 40, 24)
    elif key == "bowl":
        d.poly(c, 14, 21, 86, 21, 98, 86, 89, 97, 11, 97, 2, 86)
        d.oval(SNOW, 50, 22, 38, 20)
        d.oval(OAK, 50, 22, 32, 14)
    elif key == "leash":
        d.oval(c, 25, 71, 23, 27)
        d.oval(SNOW, 25, 71, 16, 19)
        d.bar(c, 42, 56, 88, 13, 8)
        d.oval(INK, 91, 10, 8)
    elif key == "bone":
        d.box(SNOW, 12, 36, 76, 28)
        for x in (14, 86):
            for y in (27, 73):
                d.oval(color or SNOW, x, y, 13, 25)
    elif key == "blocks":
        for x, y, f in [(2, 53, BLUE), (52, 53, RED), (27, 6, "#f9c954")]:
            d.box(f, x, y, 46, 45, 4)
            d.box(SNOW, x + 9, y + 10, 27, 25, 3)
    elif key == "bag":
        d.box(OAK, 34, 2, 32, 26, 6)
        d.box(c, 11, 13, 78, 85, 18)
        d.box("#e7b365", 19, 52, 62, 38, 6)
        d.bar(OAK, 22, 64, 78, 64, 3)
    elif key in ("window", "door"):
        d.box(WOOD, 2, 1, 96, 98)
        d.box(c if key == "window" else "#ebc493", 9, 7, 82, 86)
        if key == "window":
            d.bar(SNOW, 50, 5, 50, 95, 5)
            d.bar(SNOW, 5, 50, 95, 50, 5)
        else:
            d.oval(INK, 79, 56, 6, 3)
    elif key in ("wall", "floor", "sky", "grass"):
        d.box(
            color or {"wall": "#e9e4dc", "floor": "#bdbbb4", "sky": "#b8ddee", "grass": "#89b783"}[key],
            0,
            0,
            100,
            100,
        )
    return d


def soften(shapes):
    # Corner cutting on cloth edges. Small stitches retain their contour.
    result = Art()
    for shape in shapes:
        color, *points = shape.split()
        pts = [tuple(map(int, p.split(","))) for p in points]
        if 4 <= len(pts) <= 16:
            for _ in range(2):
                pts = [
                    ((1 - r) * x + r * u, (1 - r) * y + r * v)
                    for (x, y), (u, v) in zip(pts, pts[1:] + pts[:1])
                    for r in (0.19, 0.81)
                ]
        result.poly(color, *(n for pt in pts for n in pt))
    return result


def quilt(key):
    d = Art()
    shade, light = "#aabacb", "#edf2f8"
    if key == "heap":
        d.poly(shade, 1, 62, 14, 38, 43, 24, 69, 35, 91, 23, 99, 81, 75, 98, 42, 88, 8, 96)
        d.poly(
            SILVER,
            1,
            60,
            6,
            28,
            17,
            14,
            32,
            29,
            50,
            3,
            69,
            14,
            78,
            9,
            91,
            23,
            99,
            66,
            82,
            56,
            61,
            72,
            37,
            56,
            19,
            81,
        )
        d.poly(light, 6, 28, 18, 14, 32, 29, 43, 13, 27, 54, 16, 31)
        d.poly(light, 47, 10, 68, 14, 81, 42, 62, 22, 56, 48)
    elif key == "fold":
        for y in (65, 42, 19):
            d.box(SILVER, 2, y, 96, 33, 10)
            d.box(light, 9, y + 9, 84, 12, 4)
        d.poly(light, 3, 24, 25, 2, 97, 2, 92, 24)
    elif key == "hang":
        d.poly(shade, 3, 8, 79, 1, 99, 29, 88, 81, 22, 98)
        d.poly(SILVER, 3, 8, 79, 1, 70, 91, 54, 98, 31, 89, 12, 98)
        d.poly(light, 18, 10, 28, 9, 31, 89, 18, 95)
        d.poly(light, 55, 6, 68, 4, 55, 95, 47, 92)
    else:
        if key == "cover":
            d.poly(SILVER, 1, 94, 5, 35, 25, 27, 37, 6, 57, 2, 72, 19, 92, 29, 99, 99, 52, 93)
            d.poly(light, 5, 35, 25, 27, 37, 6, 58, 3, 69, 17, 47, 11, 30, 41, 5, 49)
        elif key == "pull":
            d.poly(SILVER, 3, 30, 19, 20, 38, 22, 62, 9, 97, 1, 100, 96, 71, 92, 49, 99, 1, 96)
            d.poly(light, 3, 30, 19, 20, 38, 22, 62, 9, 97, 1, 98, 14, 62, 18, 36, 31, 18, 26)
            d.poly(shade, 6, 32, 54, 50, 20, 41)
            d.poly(light, 5, 32, 34, 89, 15, 68)
        else:
            d.poly(SILVER, 1, 3, 96, 1, 99, 94, 76, 99, 24, 94, 1, 99)
            d.poly(light, 1, 3, 96, 1, 98, 18, 58, 23, 2, 19)
        for x, y in [(24, 48), (54, 40), (82, 48), (33, 78), (68, 72)]:
            d.oval("#b5c4d4", x, y, 2, 2)
        if key == "lift":
            d.poly(shade, 1, 99, 10, 44, 55, 23, 49, 81)
            d.poly(light, 1, 99, 10, 44, 55, 23, 42, 40, 34, 72)
    return soften(d)


def hand(key, color=None):
    d = Art()
    c = color or SKIN
    if key == "pair":
        for mirror in (False, True):
            for s in hand("hold", c):
                f, *pts = s.split()
                vals = []
                for p in pts:
                    x, y = map(int, p.split(","))
                    vals.extend([100 - x * 0.48 if mirror else x * 0.48, y])
                d.poly(f, *vals)
        return d
    if key == "reach":
        d.poly(
            c,
            6,
            67,
            24,
            46,
            29,
            25,
            32,
            21,
            36,
            21,
            38,
            25,
            36,
            41,
            47,
            11,
            51,
            8,
            55,
            9,
            56,
            13,
            48,
            38,
            65,
            5,
            69,
            3,
            73,
            5,
            74,
            9,
            61,
            40,
            82,
            16,
            87,
            15,
            90,
            18,
            90,
            22,
            72,
            48,
            68,
            58,
            88,
            52,
            94,
            52,
            98,
            56,
            97,
            60,
            83,
            66,
            60,
            82,
            42,
            86,
            32,
            98,
        )
        for x, y in [(34, 26), (51, 14), (69, 9), (85, 21), (92, 57)]:
            d.oval("#f0c0a4", x, y, 2, 3)
    elif key in ("grip", "pull"):
        d.poly(
            c,
            5,
            71,
            22,
            36,
            47,
            10,
            75,
            5,
            85,
            12,
            89,
            27,
            84,
            39,
            70,
            34,
            62,
            48,
            89,
            32,
            98,
            36,
            99,
            44,
            80,
            60,
            68,
            76,
            41,
            85,
            33,
            97,
        )
        d.poly("#f1bc99", 86, 37, 94, 34, 98, 39, 91, 46, 85, 45)
        if key == "pull":
            d.poly(c, 22, 36, 36, 14, 61, 2, 77, 5, 49, 14)
    elif key == "pinch":
        d.poly(
            c,
            4,
            69,
            29,
            31,
            55,
            7,
            86,
            5,
            99,
            14,
            96,
            23,
            75,
            18,
            55,
            26,
            49,
            44,
            65,
            46,
            90,
            29,
            97,
            33,
            94,
            43,
            74,
            63,
            54,
            72,
            34,
            96,
        )
        d.poly(c, 38, 41, 57, 29, 68, 33, 64, 40, 55, 46)
    elif key in ("point", "press"):
        d.poly(
            c, 5, 69, 28, 39, 42, 27, 91, 7, 98, 11, 97, 18, 61, 40, 78, 43, 86, 53, 71, 74, 46, 79, 34, 95
        )
        if key == "press":
            d.poly(c, 75, 14, 96, 9, 99, 17, 99, 39, 92, 44, 86, 23, 76, 25)
    elif key == "hold":
        d.poly(
            c,
            3,
            72,
            19,
            52,
            21,
            23,
            27,
            18,
            35,
            30,
            38,
            45,
            63,
            49,
            91,
            27,
            99,
            31,
            94,
            46,
            69,
            65,
            42,
            76,
            32,
            97,
        )
    else:
        d.poly(
            c,
            4,
            66,
            22,
            39,
            14,
            20,
            16,
            12,
            22,
            11,
            39,
            30,
            46,
            6,
            53,
            2,
            58,
            6,
            54,
            32,
            68,
            11,
            74,
            9,
            79,
            14,
            66,
            43,
            87,
            28,
            94,
            32,
            93,
            38,
            73,
            56,
            94,
            51,
            98,
            57,
            68,
            78,
            43,
            86,
            34,
            95,
        )
    d.poly("#89b9df", 0, 65, 13, 52, 47, 82, 32, 100, 0, 100)
    d.poly("#b5d9ef", 10, 57, 16, 51, 48, 81, 42, 88)
    return soften(d) if key != "reach" else d


def pose(key, color=None):
    # head centre, shoulders, pelvis, two knees/feet and elbows/hands
    poses = {
        "stand": (
            (50, 12),
            (50, 29),
            (50, 53),
            (38, 72, 37, 95, 63, 72, 65, 95),
            (21, 42, 18, 60, 79, 42, 82, 60),
        ),
        "sit": (
            (40, 12),
            (40, 29),
            (39, 57),
            (61, 60, 64, 95, 84, 58, 87, 93),
            (25, 45, 54, 57, 67, 42, 81, 56),
        ),
        "lie": (
            (10, 40),
            (26, 48),
            (52, 52),
            (72, 56, 95, 60, 74, 66, 94, 72),
            (39, 31, 52, 38, 36, 77, 54, 74),
        ),
        "side": (
            (11, 46),
            (26, 51),
            (52, 58),
            (69, 78, 95, 62, 71, 53, 94, 48),
            (18, 77, 7, 62, 33, 73, 18, 67),
        ),
        "bend": (
            (80, 33),
            (60, 34),
            (29, 50),
            (34, 73, 22, 95, 53, 71, 52, 94),
            (52, 59, 61, 83, 82, 54, 89, 76),
        ),
        "squat": (
            (53, 13),
            (49, 32),
            (32, 72),
            (54, 55, 65, 94, 78, 59, 79, 92),
            (22, 53, 52, 60, 80, 43, 92, 66),
        ),
        "run": (
            (64, 12),
            (53, 30),
            (42, 53),
            (29, 74, 6, 64, 76, 62, 89, 95),
            (20, 28, 12, 46, 77, 42, 92, 21),
        ),
    }
    head, shoulder, hip, legs, arms = poses["stand" if key == "back" else key]
    d = Art()
    flat = key in ("lie", "side")
    w = 10 if flat else 13
    d.bar(SKIN, *head, *shoulder, 10)
    d.oval("#415579", *hip, 10, 9)
    for i in (0, 4):
        knee, foot = legs[i : i + 2], legs[i + 2 : i + 4]
        d.bar("#415579", *hip, *knee, w)
        d.bar("#415579", *knee, *foot, w)
        d.oval("#415579", *knee, w / 2)
        d.oval(INK, *foot, 6, 4)
    d.bar(color or BLUE, *shoulder, *hip, 26 if flat else 37)
    for i in (0, 4):
        elbow, palm = arms[i : i + 2], arms[i + 2 : i + 4]
        d.bar(color or BLUE, *shoulder, *elbow, w)
        d.bar(SKIN, *elbow, *palm, w * 0.73)
        d.oval(color or BLUE, *elbow, w / 2)
        d.oval(SKIN, *palm, 5)
    x, y = head
    d.oval("#60483b", x, y, 10 if flat else 14, 17 if flat else 11)
    if key != "back":
        d.oval(SKIN, x, y + 3, 9 if flat else 12, 12 if flat else 9)
        for dx in (-4, 4):
            d.oval(INK, x + dx, y + 3, 1.2, 1.2)
    return d


def detect(kind, name):
    if kind == "hand":
        return next(
            (
                k
                for k, p in zip(HANDS, ["伸|够", "抓|握", "捏", "托", "指向", "按", "拉|拽", "打开", "双手"])
                if re.search(p, name)
            ),
            "reach",
        )
    if kind == "person":
        return next(
            (
                k
                for k, p in zip(POSES, ["站", "坐", "躺|仰卧", "侧卧", "弯腰", "蹲", "跑", "背对|背影"])
                if re.search(p, name)
            ),
            "stand",
        )
    if kind == "product" and re.search("凉被|被子|薄被|空调被", name):
        return next(
            (
                k
                for k, p in zip(QUILTS, ["展开", "堆|踢|床尾", "折叠", "掀", "拉", "覆盖|盖在", "垂"])
                if re.search(p, name)
            ),
            "spread",
        )
    if kind in ("prop", "surface"):
        if "儿童桌" in name:
            return "table"
        if "长椅" in name or "长凳" in name:
            return "bench"
        return next((k for k, (_, p, _) in PROPS.items() if re.search(p, name)), "")
    return ""


def illustration(kind, key, name, color=None):
    if not color:
        color = next(
            (
                c
                for word, c in [
                    ("蓝墙", "#a9cadd"),
                    ("蓝色", BLUE),
                    ("红色", RED),
                    ("米白", SNOW),
                    ("木面", "#deb88f"),
                    ("木地板", "#cda87e"),
                    ("浅灰", "#cdd3d6"),
                ]
                if word in name
            ),
            None,
        )
    if kind == "product" and key in QUILTS:
        return quilt(key)
    if kind == "hand" and key in HANDS:
        return hand(key, color)
    if kind == "person" and key in POSES:
        return pose(key, color)
    if kind in ("prop", "surface") and key in PROPS:
        return prop(key, color)
    return []


def additional_views(kind, base):
    """Generic silhouettes only. Custom views from the product folder win by ID."""
    if kind == "quilt":
        for key, (name, ratio) in QUILTS.items():
            if key != "spread":
                yield key, name, ratio, "手持" if key in ("pull", "lift") else "平放", quilt(key)
    if kind == "cross":
        yield (
            "flat",
            "平铺",
            1.05,
            "平放",
            [
                "#e1b451 50,2 92,28 52,60 48,60 8,28 50,2 50,6 14,28 50,57 86,28 50,6",
                "#f2c568 46,58 54,58 54,69 68,69 68,76 54,76 54,98 46,98 46,76 32,76 32,69 46,69",
            ],
        )
        d = Art()
        d.box("#335367", 1, 1, 98, 98, 8)
        d.box("#f5ebdf", 7, 7, 86, 86, 4)
        d.poly("#e1b451", 18, 12, 50, 51, 82, 12, 86, 12, 51, 55, 49, 55, 14, 12)
        d.poly(
            "#e8b04c",
            46,
            52,
            54,
            52,
            54,
            61,
            66,
            61,
            66,
            69,
            54,
            69,
            54,
            85,
            46,
            85,
            46,
            69,
            34,
            69,
            34,
            61,
            46,
            61,
        )
        yield "gift", "礼盒展示", 0.95, "平放", d
        yield "worn", "佩戴", 0.87, "颈部", base
        yield "held", "手持悬垂", 0.48, "手持", base
    if kind == "bag":
        d = Art()
        d.box(OAK, 35, 1, 30, 33, 6)
        d.box("#e5b573", 5, 17, 90, 81, 11)
        d.oval(OAK, 50, 25, 44, 18)
        d.oval("#573c2a", 50, 25, 38, 12)
        d.box(WOOD, 21, 52, 58, 35, 7)
        yield "opened", "敞开", 1, "平放", d
        d = Art()
        d.poly(WOOD, 14, 7, 49, 1, 83, 18, 97, 89, 69, 100, 5, 90)
        d.poly("#edbd82", 14, 7, 46, 21, 69, 100, 5, 90)
        d.box(OAK, 18, 45, 34, 32, 5)
        yield "side", "侧面", 0.58, "平放", d
        yield "carried", "背负", 0.81, "上身", prop("bag")
