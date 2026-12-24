#!/usr/bin/env python3
"""Lingtu cover delivery client. Local source projects are read only."""

import argparse
import base64
import hashlib
import http.client
import json
import os
import re
import sqlite3
import subprocess
import sys
import time
import uuid
from contextlib import closing
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[4]
ORIGINS = {"local": "http://127.0.0.1:3459", "production": "https://create.ailingtu.cn"}
FM = r"FM-[A-F0-9]{12}"


def check(ok, message):
    if not ok:
        raise ValueError(message)


def sha(b):
    return hashlib.sha256(b).hexdigest()


def dump(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def file_json(p):
    return json.loads(p.read_text(encoding="utf8"))


def save(p, obj):
    tmp = p.with_suffix(".tmp")
    with tmp.open("w", encoding="utf8") as f:
        f.write(dump(obj))
        f.flush()
        os.fsync(f.fileno())
    tmp.replace(p)


def cli_organization(env):
    # Only read the selected workspace. Never send credentials to a configurable origin.
    base = os.getenv("LINGTU_CONFIG_DIR")
    if not base:
        if sys.platform == "darwin":
            parent = Path.home() / "Library/Application Support"
        elif os.name == "nt":
            parent = Path(os.getenv("APPDATA") or Path.home() / "AppData/Roaming")
        else:
            parent = Path(os.getenv("XDG_CONFIG_HOME") or Path.home() / ".config")
        base = parent / "lingtu"
    path = Path(base) / "config.json"
    if not path.is_file():
        return None
    name = "development" if env == "local" else "production"
    config = file_json(path).get("environments", {}).get(name, {}).get("create", {})
    org = config.get("organization")
    if org:
        check(
            config.get("origin", ORIGINS[env]).rstrip("/") == ORIGINS[env],
            "CLI 环境地址与推送地址不一致",
        )
        check(re.fullmatch("[a-zA-Z0-9_-]{1,191}", org), "工作区编号无效")
    return org


def acquire(lock):
    if os.name == "nt":
        import msvcrt

        lock.seek(0)
        msvcrt.locking(lock.fileno(), msvcrt.LK_LOCK, 1)
    else:
        import fcntl

        fcntl.flock(lock, fcntl.LOCK_EX)


class OverwriteRejected(ValueError):
    pass


class API:
    def __init__(self, env):
        self.env = env
        self.origin = ORIGINS[env]
        self.key = None
        self.org = None

    def auth(self):
        dev = self.env == "local"
        key = os.getenv(
            "LINGTU_DEVELOPMENT_CREATE_API_KEY" if dev else "LINGTU_CLI_KEY"
        )
        if not key and sys.platform == "darwin":
            account = (
                ("development" if dev else "production") + ":create:" + self.origin
            )
            r = subprocess.run(
                [
                    "/usr/bin/security",
                    "find-generic-password",
                    "-s",
                    "lingtu-cli",
                    "-a",
                    account,
                    "-w",
                ],
                capture_output=True,
                check=False,
                timeout=25,
            )
            value = r.stdout.strip()
            if value.startswith(b"go-keyring-base64:"):
                value = base64.b64decode(value.split(b":", 1)[1], validate=True)
            key = value.decode("ascii")
        check(
            re.fullmatch(r"ltak_[A-Za-z0-9_-]{43}", key or ""),
            "请登录对应环境，或配置当前环境的用户 API Key",
        )
        return key

    def call(self, path, body=None):
        if not self.key:
            if path.startswith("covers/FM-"):
                self.org = cli_organization(self.env)
            self.key = self.auth()
        url = urlsplit(self.origin)
        conn = (
            http.client.HTTPSConnection
            if url.scheme == "https"
            else http.client.HTTPConnection
        )(url.hostname, url.port, timeout=50)
        try:
            conn.request(
                "POST" if body else "GET",
                "/api/agent/" + path,
                body,
                {
                    "Authorization": "Bearer " + self.key,
                    **({"X-Organization-Id": self.org} if self.org else {}),
                    "Content-Type": "application/json",
                },
            )
            reply = conn.getresponse()
            status = reply.status
            raw = reply.read()
        finally:
            conn.close()
        if status != 200:
            if status == 409 and path == "covers/hall" and body and "overwrite" in json.loads(body):
                raise OverwriteRejected("覆盖冲突，请核对原图版本、同商品重复图片和请求编号")
            reason = {
                400: "提交内容有误",
                401: "凭据不可用",
                403: "工作区权限不足或产品授权已失效",
                404: "找不到记录或产品已停用",
                409: "提交编号冲突",
                413: "请求过大",
                429: "操作频繁，请稍后重试",
            }.get(status, "请求失败")
            raise ValueError(f"HTTP {status} {reason}")
        return json.loads(raw)

    def hall(self, query):
        return self.call("creator-hall?" + query)

    def products(self):
        page = 0
        while True:
            data = self.hall("page=" + str(page))
            check(data["state"] == "enabled", "当前账号尚未开通自由投稿")
            for item in data["items"]:
                yield {"accountId": data["accountId"], **item}
            if not data["hasMore"]:
                return
            page += 1

    def detail(self, pid, account):
        check(re.fullmatch(r"[a-zA-Z0-9_-]{1,191}", pid), "商品 ID 无效")
        data = self.hall("productId=" + pid)
        check(data["id"] == pid, "商品不匹配")
        check(data["accountId"] == account,
              f"当前 CLI 账号 {data['accountId']} 与指定创作人 {account} 不符，已停止投稿")
        target = {k: data[k] for k in ("id", "name", "accountId")}
        return target, data["creatorGrant"], data["suggestedCount"]


def checked(root, path):
    path = Path(os.path.abspath(path))
    check(
        path.is_relative_to(root) and path.resolve() == path and path.is_file(),
        "文件缺失、越界或是软链接 " + str(path),
    )
    return path


def catalog(root):
    base = root / ".dashboard"
    if not (base / "cover-catalog.sqlite").exists():
        return []
    index = checked(root, base / "cover-catalog.sqlite")
    with closing(sqlite3.connect(index.as_uri() + "?mode=ro", uri=True)) as con:
        rows = con.execute(
            "select number,grid_id,cell from covers order by number desc"
        ).fetchall()
    grids = {}
    for n, g, i in rows:
        check(re.fullmatch("[a-f0-9]{32}", g) and 1 <= i <= 16, "封面目录索引异常")
        if g not in grids:
            names = set()
            for f in [
                base / "cover-requests" / (g + ".json"),
                base / "batches" / ("cover-" + g + ".json"),
            ]:
                if f.exists():
                    name = file_json(checked(root, f)).get("product")
                    if name:
                        names.add(name)
            folder = base / "cover-grids" / g
            if len(names) != 1 or folder.resolve() != folder or not folder.is_dir():
                grids[g] = None
            else:
                stamp = folder / "original"
                grids[g] = {
                    "grid": g,
                    "product": names.pop(),
                    "time": (stamp if stamp.is_file() else folder).stat().st_mtime,
                    "cells": {},
                }
        if grids[g] and (base / "cover-grids" / g / (f"{i:02d}.jpg")).is_file():
            grids[g]["cells"][i] = f"FM-{n:06d}"
    return sorted(
        (x for x in grids.values() if x and x["cells"]),
        key=lambda x: x["time"],
        reverse=True,
    )


def source(root, path, source_id, local, title):
    f = checked(root, path)
    check(0 < f.stat().st_size <= 4 * 1024 * 1024, "单图超过上限或为空 " + f.name)
    data = f.read_bytes()
    check(
        data.startswith((b"\xff\xd8\xff", b"\x89PNG\r\n\x1a\n"))
        or (data[:4] == b"RIFF" and data[8:12] == b"WEBP"),
        "仅支持 JPEG、PNG 或 WebP",
    )
    return {
        "sourceId": source_id,
        "local": local,
        "title": title[:120],
        "path": str(f),
        "sha256": sha(data),
        "size": len(data),
    }


def select(root, a):
    product = a.product
    check(not a.original or a.grid or a.fm or a.all_grids, "--original 只适用于封面组")
    check(
        product and Path(product).name == product and product not in (".", ".."),
        "商品原目录名无效",
    )
    if a.image:
        check(
            a.asset_id and re.fullmatch("[A-Za-z0-9_-]{1,90}", a.asset_id),
            "单图需要稳定的 --asset-id",
        )
        check((root / "产品素材" / product).is_dir(), "本地商品不存在")
        f = Path(a.image).expanduser()
        check(
            f.is_absolute() and f.suffix.lower() in (".jpg", ".jpeg", ".webp", ".png"),
            "请明确指定图片绝对路径",
        )
        sid = "image-" + str(uuid.uuid5(uuid.NAMESPACE_URL, product + "/" + a.asset_id))
        return [
            source(
                f.parent.resolve(),
                f.parent.resolve() / f.name,
                sid,
                "image:" + a.asset_id,
                product,
            )
        ]
    check(not a.asset_id, "--asset-id 只适用于单图")
    if a.files:
        result = []
        for s in a.files:
            f = checked(root, root / s)
            rel = f.relative_to(root)
            check(rel.parts[:2] == ("交付内容", product), "指定交付图必须属于当前商品")
            sid = "file-" + str(uuid.uuid5(uuid.NAMESPACE_URL, rel.as_posix()))
            result.append(
                source(root, f, sid, rel.as_posix(), f.parent.name + " " + f.stem)
            )
        return result
    if a.plans:
        result = []
        for plan in a.plans:
            plan = str(uuid.UUID(plan))
            folder = root / ".dashboard" / "cover-plans" / plan
            meta = file_json(checked(root, folder / "方案.json"))
            check(meta["product"] == product, "方案与商品不匹配")
            result.append(
                source(root, folder / "01.jpg", "plan-" + plan, plan, meta["title"])
            )
        return result
    grids = [g for g in catalog(root) if g["product"] == product]
    check(grids, "没有找到该商品的封面组")
    index = {code: (g["grid"], i) for g in grids for i, code in g["cells"].items()}
    if a.fm:
        codes = [c.upper() for c in a.fm]
    elif a.all_grids:
        codes = list(index)
    else:
        group = (
            grids[0]
            if a.grid == "latest"
            else next((g for g in grids if g["grid"] == a.grid), None)
        )
        check(group, "该组不属于当前商品")
        cells = a.cells or list(range(1, 17))
        check(all(i in group["cells"] for i in cells), "组内有缺图，请明确指定现有位置")
        codes = [group["cells"][i] for i in cells]
    result = []
    for code in codes:
        check(code in index, "本地封面不存在或与商品不匹配 " + code)
        g, i = index[code]
        folder = root / ".dashboard" / "cover-grids" / g
        f = folder / (f"{i:02d}.jpg")
        preview = folder / "captioned" / f.name
        if not a.original and preview.is_file():
            f = preview
        result.append(source(root, f, f"grid-{g}-{i:02d}", code, product + " " + code))
    return result


def store(home):
    for d in [home, home / "receipts", home / "snapshots"]:
        d.mkdir(mode=0o700, parents=True, exist_ok=True)
    db = sqlite3.connect(home / "bindings.sqlite")
    db.row_factory = sqlite3.Row
    db.executescript("""
    CREATE TABLE IF NOT EXISTS jobs(request TEXT PRIMARY KEY, manifest TEXT, receipt TEXT);
    CREATE TABLE IF NOT EXISTS links(request TEXT, product TEXT, target TEXT, source TEXT,
       digest TEXT, code TEXT, local TEXT, version TEXT, PRIMARY KEY(request,source));
    CREATE INDEX IF NOT EXISTS bycode ON links(code);
    CREATE INDEX IF NOT EXISTS bysource ON links(target,source,digest);
    """)
    return db


def snapshot(home, item):
    return home / "snapshots" / (item["sha256"] + Path(item["path"]).suffix.lower())


def bytes_for(home, item):
    b = snapshot(home, item).read_bytes()
    check(sha(b) == item["sha256"], "快照校验失败，已停止推送")
    return b


def sync_dashboard_post(root, m, batch):
    if not root or m.get("origin") != "https://create.ailingtu.cn":
        return
    db_path = Path(root) / ".dashboard" / "creator-tasks.sqlite3"
    if not db_path.is_file():
        return
    target = m.get("target") or {}
    account = target.get("accountId")
    remote = target.get("id")
    if not account or not remote or not batch:
        return
    hashes = [item["sha256"] for item in m.get("items", []) if isinstance(item.get("sha256"), str)]
    if not hashes:
        return
    try:
        with sqlite3.connect(db_path, timeout=10) as dash_db:
            row = dash_db.execute(
                "SELECT binding FROM tasks WHERE account=? AND remote=? ORDER BY rowid DESC LIMIT 1",
                (account, remote),
            ).fetchone()
            if not row:
                return
            dash_db.execute(
                "INSERT OR REPLACE INTO posts(request, binding, batch, hashes) VALUES(?,?,?,?)",
                (m["requestId"], row[0], batch, json.dumps(hashes)),
            )
    except sqlite3.Error:
        pass


def accept(db, home, m, r, root=None):
    target = m["target"]
    check(r["found"] and (r["accountId"], r["productId"]) ==
          (target["accountId"], target["id"]), "回执目标不符")
    check(len(r["covers"]) == len(m["items"]), "回执张数不符")
    if m.get("overwrite"):
        check(r["covers"][0]["code"] == m["overwrite"]["code"], "覆盖回执编号不符")
    out = []
    with db:
        for item, c in zip(m["items"], r["covers"]):
            check(
                re.fullmatch(FM, c["code"])
                and re.fullmatch("[a-f0-9]{64}", c["version"]),
                "回执编号或版本无效",
            )
            db.execute(
                "INSERT OR REPLACE INTO links VALUES(?,?,?,?,?,?,?,?)",
                (
                    m["requestId"],
                    m["product"],
                    target["id"],
                    item["sourceId"],
                    item["sha256"],
                    c["code"],
                    item["local"],
                    c["version"],
                ),
            )
            out.append(
                {
                    "local": item["local"],
                    "code": c["code"],
                    "creatorName": c.get("creatorName"),
                    "reused": bool(c.get("reused")),
                    "visible": bool(
                        c["publishedAt"]
                        and not c["withdrawnAt"]
                        and not c.get("removedAt")
                    ),
                }
            )
        db.execute(
            "UPDATE jobs SET receipt=? WHERE request=?", (dump(r), m["requestId"])
        )
        save(
            home / "receipts" / (m["requestId"] + ".json"),
            {"manifest": m, "receipt": r},
        )
    if not m.get("overwrite"):
        sync_dashboard_post(root, m, r["id"])
    return {"requestId": m["requestId"], "batch": r["id"], "covers": out}


def deliver(api, db, home, m, grant=None, root=None):
    target = m["target"]
    request = m["requestId"]
    check(m["origin"] == api.origin and "accountId" in target, "仅支持当前环境的自由投稿")
    query = "requestId=" + str(uuid.UUID(request))
    if grant is None:
        receipt = api.hall(query)
        if receipt["found"]:
            return accept(db, home, m, receipt, root=root)
        current, grant, available = api.detail(target["id"], target["accountId"])
        check(current == target and sha(grant.encode()) == m["grantHash"], "商品或授权已变化")
        check(m.get("overwrite") or available >= len(m["items"]), "剩余可投稿张数不足")
    data = {"productId": target["id"], "creatorGrant": grant, "requestId": request,
            "images": [base64.b64encode(bytes_for(home, i)).decode() for i in m["items"]]}
    if m.get("overwrite"):
        data["overwrite"] = m["overwrite"]
    try:
        result = api.call("covers/hall", dump(data).encode())
    except OverwriteRejected:
        with db:
            db.execute("UPDATE jobs SET receipt=? WHERE request=?", (dump({"rejected": True}), request))
        raise
    receipt = api.hall(query)
    check(receipt.get("id") == result["id"], "投稿回执待核对")
    return accept(db, home, m, receipt, root=root)


def run(a, api, db, home):
    root = Path(a.root).resolve()
    cmd = a.command
    if cmd == "products":
        return [
            p
            for p in api.products()
            if a.query.casefold() in " ".join(str(v) for v in p.values()).casefold()
        ]
    if cmd == "grids":
        return [
            dict(g, cells=dict(sorted(g["cells"].items())))
            for g in catalog(root)
            if not a.product or g["product"] == a.product
        ]
    if cmd == "jobs":
        return [
            {
                "requestId": r,
                "done": bool(v),
                "product": json.loads(m)["product"],
                "target": json.loads(m)["target"]["name"],
                "count": len(json.loads(m)["items"]),
            }
            for r, m, v in db.execute("SELECT * FROM jobs ORDER BY rowid DESC")
        ]
    if cmd == "retry":
        row = db.execute(
            "SELECT manifest,receipt FROM jobs WHERE request=?", (a.request,)
        ).fetchone()
        check(row, "没有该提交记录")
        m = json.loads(row[0])
        if row[1]:
            return json.loads(row[1])
        check("accountId" in m["target"], "旧任务仅支持查阅")
        pin = home / "account-id"
        if pin.exists():
            check(int(pin.read_text().strip()) == m["target"]["accountId"], "原投稿账号与本机指定账号不同")
        if not a.send:
            return {k: v for k, v in m.items() if k != "grantHash"}
        return deliver(api, db, home, m, root=root)
    if cmd in ("history", "lookup"):
        val = a.value
        if cmd == "lookup":
            val = val.upper()
            check(re.fullmatch(FM, val), "请输入 12 位广场 FM 编号")
            sql = "l.code=?"
        else:
            sql = "? IN (l.local,l.source,l.product,l.code)"
        rows = db.execute(
            "SELECT l.*,j.manifest,j.receipt FROM links l JOIN jobs j ON j.request=l.request WHERE "
            + sql
            + " ORDER BY l.rowid DESC",
            (val,),
        )
        out = []
        for row in rows:
            m = json.loads(row["manifest"])
            i = next(i for i in m["items"] if i["sourceId"] == row["source"])
            snap = snapshot(home, i)
            out.append(
                {
                    "code": row["code"],
                    "creatorName": next(
                        (
                            v.get("creatorName")
                            for v in json.loads(row["receipt"])["covers"]
                            if v["code"] == row["code"]
                        ),
                        None,
                    ),
                    "sourceId": i["sourceId"],
                    "local": i["local"],
                    "product": row["product"],
                    "target": m["target"],
                    "requestId": m["requestId"],
                    "version": row["version"],
                    "time": m["time"],
                    "original": i["path"],
                    "snapshot": str(snap),
                    "verified": snap.is_file()
                    and sha(snap.read_bytes()) == i["sha256"],
                }
            )
        result = {"localRecords": out}
        if cmd == "lookup" and (a.remote or not out):
            check(not any("accountId" in v["target"] for v in out), "自由投稿请在我的投稿核对状态")
            r = api.call("covers/" + val)
            hit = r["match"]
            check(hit["code"] == val, "反查结果不匹配")
            if out:
                check(
                    all(
                        (
                            v["sourceId"],
                            v["version"],
                            v["target"]["id"],
                            v["target"]["spaceId"],
                        )
                        == (
                            hit["sourceId"],
                            hit["version"],
                            r["productId"],
                            r["spaceId"],
                        )
                        for v in out
                    ),
                    "本机与服务端记录不一致",
                )
            result["remote"] = {
                "productId": r["productId"],
                "spaceId": r["spaceId"],
                "match": hit,
            }
            grid = re.fullmatch(r"grid-([a-f0-9]{32})-(\d{2})", hit["sourceId"])
            if not out and grid:
                result["candidate"] = [
                    {"product": g["product"], "local": g["cells"].get(int(grid[2]))}
                    for g in catalog(root)
                    if g["grid"] == grid[1]
                ]
        return result
    check(not a.cells or a.grid, "--cells 必须配合 --grid")
    items = select(root, a)
    check(
        items and len({i["sourceId"] for i in items}) == len(items),
        "清单为空或有重复编号",
    )
    if cmd == "preview":
        return items
    pin = home / "account-id"
    account = int(pin.read_text().strip()) if pin.exists() else a.account
    check(account and account > 0 and a.account in (None, account), "请核对本机指定的创作人账号或提供 --account")
    t, grant, available = api.detail(a.target, account)
    overwrite = None
    if a.overwrite is not None:
        code = a.overwrite.upper()
        check(len(items) == 1 and re.fullmatch(FM, code), "覆盖需指定一个线上 FM 编号和一张新图")
        current = api.hall("productId=" + t["id"] + "&overwrite=" + code)
        check((current.get("accountId"), current.get("productId"), current.get("code")) ==
              (account, t["id"], code) and re.fullmatch("[a-f0-9]{64}", current.get("expectedVersion", "")),
              "无法核对原封面，请检查线上版本和投稿人")
        overwrite = {"code": code, "expectedVersion": current["expectedVersion"]}
    todo = []
    skip = []
    for i in items:
        hit = db.execute(
            "SELECT code FROM links l WHERE target=? AND source=? AND digest=? AND NOT EXISTS (SELECT 1 FROM links newer WHERE newer.code=l.code AND newer.rowid>l.rowid AND newer.version<>l.version) ORDER BY rowid DESC LIMIT 1",
            (t["id"], i["sourceId"], i["sha256"]),
        ).fetchone()
        if hit and not overwrite:
            skip.append({"local": i["local"], "code": hit[0]})
        else:
            todo.append(i)
    check(len({i["sha256"] for i in todo}) == len(todo), "封面内容重复")
    check(sum(i["size"] for i in todo) <= 16 << 20, "单次投稿合计不能超过 16 MB")
    check(overwrite or len(todo) <= min(32, available), f"剩余可投稿 {available} 张，请重新选择")
    plan = {"product": a.product, "target": t, "skipped": skip, "items": todo,
            "origin": api.origin, "available": available}
    if overwrite:
        plan["overwrite"] = overwrite
    plan_id = sha(dump([plan, sha(grant.encode())]).encode())[:16]
    if not a.send:
        return dict(plan, planId=plan_id)
    check(a.send == plan_id, "待发图片、账号、目标或额度已变化，请重新预览")
    if not todo:
        return plan
    for request, manifest in db.execute("SELECT request,manifest FROM jobs WHERE receipt IS NULL"):
        pending = json.loads(manifest)
        if pending["target"]["id"] == t["id"]:
            check(not {i["sha256"] for i in todo}.intersection(i["sha256"] for i in pending["items"]),
                  "存在待核对投稿，请先查 retry " + request)
    for i in todo:
        path = snapshot(home, i)
        if not path.exists():
            raw = checked(Path(i["path"]).parent if a.image else root, i["path"]).read_bytes()
            check(sha(raw) == i["sha256"], "文件已变化，请重新预览")
            tmp = path.with_suffix(".tmp")
            tmp.write_bytes(raw)
            tmp.replace(path)
        bytes_for(home, i)
    request = str(uuid.uuid4())
    m = dict(plan, requestId=request, time=time.strftime("%Y-%m-%dT%H:%M:%S%z"),
             grantHash=sha(grant.encode()))
    with db:
        db.execute("INSERT INTO jobs VALUES(?,?,NULL)", (request, dump(m)))
    return {"skipped": skip, "sent": deliver(api, db, home, m, grant, root=root)}


def parse():
    p = argparse.ArgumentParser(description="灵途封面推送")
    p.add_argument("--env", choices=ORIGINS, default="local", help="默认本地开发环境")
    p.add_argument("--root", default=str(ROOT))
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("products").add_argument("query", nargs="?", default="")
    sub.add_parser("grids").add_argument("product", nargs="?")
    sub.add_parser("jobs")
    c = sub.add_parser("lookup")
    c.add_argument("value")
    c.add_argument("--remote", action="store_true")
    sub.add_parser("history").add_argument("value")
    c = sub.add_parser("retry")
    c.add_argument("request")
    c.add_argument("--send", action="store_true")
    for cmd in ("push", "preview"):
        c = sub.add_parser(cmd)
        c.add_argument("product")
        g = c.add_mutually_exclusive_group(required=True)
        for flag in ("fm", "files", "plans"):
            g.add_argument("--" + flag, nargs="+")
        g.add_argument("--image")
        c.add_argument("--asset-id")
        g.add_argument("--grid")
        g.add_argument("--all-grids", action="store_true")
        c.add_argument("--cells", nargs="+", type=int)
        c.add_argument("--original", action="store_true")
        if cmd == "push":
            c.add_argument("--target", required=True)
            c.add_argument("--overwrite", metavar="FM_CODE", help="覆盖本人已投稿的一张线上封面，保留原编号")
            c.add_argument("--account", type=int)
            c.add_argument("--send", metavar="PLAN_ID")
    return p.parse_args()


def main(client=API):
    os.umask(0o077)
    a = parse()
    home = Path.home() / ".lingtu" / "cover-push" / a.env
    try:
        home.mkdir(mode=0o700, parents=True, exist_ok=True)
        with (home / "lock").open("a") as lock:
            acquire(lock)
            with closing(store(home)) as db:
                result = run(a, client(a.env), db, home)
        print(
            json.dumps({"env": a.env, "result": result}, ensure_ascii=False, indent=2)
        )
    except (
        ValueError,
        OSError,
        sqlite3.Error,
        KeyError,
        TypeError,
        http.client.HTTPException,
        subprocess.SubprocessError,
    ) as e:
        detail = re.sub(r"ltak_[a-zA-Z0-9_-]+", "[隐藏]", str(e))
        if getattr(a, "send", None):
            detail += "。发送结果未知时，先查 jobs，再按原 requestId 重试。"
        print("失败：" + detail, file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
