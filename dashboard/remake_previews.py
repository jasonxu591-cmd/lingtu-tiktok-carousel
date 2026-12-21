"""Read the original post, keeping a local thumbnail independent of expiring media URLs."""

from collections import OrderedDict
from datetime import datetime, timezone
import hashlib
import io
import json
import os
import re
from tempfile import NamedTemporaryFile
from threading import BoundedSemaphore, Lock
from time import monotonic
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, build_opener


POST = re.compile(r"https://(?:(?:www|m)\.)?tiktok\.com/(@[\w.-]+)/(photo|video)/([0-9]{1,24})/?(?:[?#][^\s]*)?", re.I)
SHORT = re.compile(r"https://(?:(?:www\.)?tiktok\.com/t|(?:vt|vm)\.tiktok\.com)/[\w-]+/?(?:[?#][^\s]*)?", re.I)
STATE = re.compile(rb'<script\b[^>]*\bid=["\']__UNIVERSAL_DATA_FOR_REHYDRATION__["\'][^>]*>(.*?)</script>', re.S)
MAX_IMAGE = 12 * 1024 * 1024


def check_url(url, media):
    parts = urlsplit(url)
    host = parts.hostname or ""
    if (parts.scheme != "https" or parts.netloc.lower() != host or "\\" in url or
            not re.fullmatch(r"[a-z0-9.-]+", host)):
        raise ValueError("无效链接")
    allowed = (host.endswith((".tiktokcdn.com", ".tiktokcdn-us.com", ".tiktokcdn-eu.com", ".tiktokv.com"))
               if media else host in {"www.tiktok.com", "tiktok.com", "m.tiktok.com", "vm.tiktok.com", "vt.tiktok.com"})
    if not allowed:
        raise ValueError("不支持的地址")


class PostRedirects(HTTPRedirectHandler):
    max_redirections = 4

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        check_url(newurl, False)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch(url, *, media=False):
    check_url(url, media)
    limit = MAX_IMAGE if media else 4 * 1024 * 1024
    opener = build_opener(PostRedirects())
    with opener.open(url, timeout=6) as response:
        content = response.read(limit + 1)
        if len(content) > limit:
            raise ValueError("内容过大")
        return response.url, content


def post_details(body, title=None, stats=None, fetched=None):
    def text(value):
        return value.strip()[:12000] if isinstance(value, str) else ""

    metrics = {}
    if isinstance(stats, dict):
        for key, field in (("views", "playCount"), ("likes", "diggCount"), ("comments", "commentCount"),
                           ("shares", "shareCount"), ("saves", "collectCount")):
            value = str(stats.get(key, stats.get(field)))
            if re.fullmatch(r"[0-9]{1,15}", value):
                metrics[key] = int(value)
    return {"body": text(body), "title": text(title), "metrics": metrics, "fetchedAt": text(fetched)}


def video_archive(root, post_id):
    work = root / ".work"
    for path in work.glob("*/source/reference-analysis.json"):
        if not path.resolve().is_relative_to(work.resolve()):
            continue
        data = read_file(path)
        match = POST.fullmatch(str(data.get("reference")))
        if match and match[2] == "video" and match[3] == post_id:
            video = path.with_name("reference.mp4")
            return data, video if video.is_file() and not video.is_symlink() else None
    return {}, None


def parse_post(content, post_id):
    match = STATE.search(content)
    if not match:
        raise ValueError("未找到作品")
    scope = json.loads(match[1])["__DEFAULT_SCOPE__"]
    post = scope["webapp.video-detail"]["itemInfo"]["itemStruct"]
    if str(post["id"]) != post_id:
        raise ValueError("作品编号不匹配")
    details = post_details(post.get("desc"), (post.get("imagePost") or {}).get("title"),
                           post.get("stats") or post.get("statsV2"), datetime.now(timezone.utc).isoformat())
    images = (post.get("imagePost") or {}).get("images")
    if isinstance(images, list) and images:
        return [((image.get("imageURL") or {}).get("urlList") or []) for image in images], None, details
    if post.get("imagePost") is not None or not post["video"].get("duration"):
        raise ValueError("无法确定作品类型")
    return [], post["video"]["cover"], details


def read_file(path):
    try:
        if path.stat().st_size <= 4 * 1024 * 1024:
            data = json.loads(path.read_bytes())
            if isinstance(data, dict):
                return data
    except (OSError, ValueError):
        pass
    return {}


def local_cases(root):
    """Map archived case links to the original post, even when several batches share a case."""
    work = root / ".work"
    aliases, originals = {}, {}
    for path in work.glob("*/source/case.json"):
        if not path.resolve().is_relative_to(work.resolve()):
            continue
        data = read_file(path).get("data")
        result = data.get("result") if isinstance(data, dict) else None
        if not isinstance(result, dict) or result.get("coverOnly"):
            continue
        source = result.get("originalUrl")
        match = POST.fullmatch(source) if isinstance(source, str) else None
        if not match or not result.get("id"):
            continue
        aliases[f"https://create.ailingtu.cn/cases/{result['id']}"] = source
        first = path.with_name("case-01.img")
        if isinstance(result.get("images"), list) and result["images"] and first.is_file() and first.resolve().is_relative_to(work.resolve()):
            originals[match[3]] = (len(result["images"]), first)
    return aliases, originals


def write_atomic(path, data):
    with NamedTemporaryFile(dir=path.parent, delete=False) as file:
        file.write(data)
    os.replace(file.name, path)


class Previews:
    def __init__(self, root):
        self.root = root
        self.cache = root / ".dashboard" / "remake-previews"
        self.slots = BoundedSemaphore(3)
        self.locks = [Lock() for _ in range(32)]

        self.posts = OrderedDict()
        self.post_lock = Lock()

    def _post(self, post_id, author):
        # Keep signed image locations in memory only. Refresh on expiry or failed download.
        with self.post_lock:
            saved = self.posts.get(post_id)
            if saved and saved[0] > monotonic():
                return saved[1]
        url = f"https://www.tiktok.com/{author}/video/{post_id}"
        result = parse_post(fetch(url)[1], post_id)
        with self.post_lock:
            self.posts[post_id] = (monotonic() + 300, result)
            if len(self.posts) > 64:
                self.posts.popitem(last=False)
        return result

    def _remote(self, post_id, author, number, expected=None):
        pages, video, _ = self._post(post_id, author)
        if expected and len(pages) != expected:
            raise ValueError("图集页数已变化")
        urls = pages[number - 1] if pages else [video]
        for candidate in urls[:3]:
            try:
                return len(pages) or None, self._picture(fetch(candidate, media=True)[1])
            except (ValueError, OSError):
                continue
        with self.post_lock:
            self.posts.pop(post_id, None)
        raise ValueError("未取得案例图片")

    @staticmethod
    def _picture(content):
        from PIL import Image, ImageOps

        with Image.open(io.BytesIO(content)) as image:
            if image.width * image.height > 32000000:
                raise ValueError("图片尺寸过大")
            image.thumbnail((1920, 2560))
            return ImageOps.exif_transpose(image).convert("RGB")

    @staticmethod
    def _save(path, image):
        output = io.BytesIO()
        image.save(output, "WEBP", quality=88)
        write_atomic(path, output.getvalue())

    def _local(self, post_id, number):
        local = local_cases(self.root)[1].get(post_id)
        if local:
            count, first = local
            path = first.with_name(f"case-{number:02d}.img")
            if (number <= count and path.is_file() and not path.is_symlink()
                    and path.stat().st_size <= MAX_IMAGE):
                return count, self._picture(path.read_bytes())
        return None

    def get(self, source):
        match = POST.fullmatch(source)
        if not match and not SHORT.fullmatch(source):
            raise ValueError("链接无效")
        key = match[3] if match else hashlib.sha256(source.split("?")[0].encode()).hexdigest()
        with self.locks[int(key[:4], 16) % len(self.locks)], self.slots:
            self.cache.mkdir(parents=True, exist_ok=True)
            meta = self.cache / (key + ".json")
            saved = read_file(meta)
            cover = self.cache / (key + ".webp")
            if saved and cover.is_file() and (saved.get("post") or saved.get("kind") == "video"):
                return saved
            if not match:
                resolved, _ = fetch(source)
                match = POST.fullmatch(resolved)
                if not match:
                    raise ValueError("无法解析分享链接")
            post_id = match[3]
            post = f"https://www.tiktok.com/{match[1]}/{match[2]}/{post_id}"
            if saved.get("imageCount") and cover.is_file():
                # Older cover-only cache entries need no network request to upgrade.
                saved["post"] = post
                write_atomic(meta, json.dumps(saved).encode())
                return saved
            count, image = self._local(post_id, 1) or self._remote(post_id, match[1], 1)
            if count is None and match[2] == "photo":
                raise ValueError("未取得图集")
            if count:
                self._save(self.cache / f"{post_id}-1.webp", image)
            image.thumbnail((600, 800))
            self._save(cover, image)
            result = {"imageCount": count, "kind": "photo" if count else "video", "post": post,
                      "cover": f"/api/remakes/covers/{key}"}
            write_atomic(meta, json.dumps(result).encode())
            return result

    def details(self, source):
        preview = self.get(source)
        match = POST.fullmatch(preview.get("post") or source)
        if not match:
            raise ValueError("无法确定原帖")
        author, _, post_id = match.groups()
        base = {"author": author, "post": preview.get("post") or source}
        if preview["kind"] == "video":
            notes, video = video_archive(self.root, post_id)
            if video:
                base["video"] = f"/api/remakes/videos/{post_id}"
            if notes.get("description"):
                base.update(post_details(notes["description"]))
        else:
            local = local_cases(self.root)[1].get(post_id)
            if local:
                case = read_file(local[1].with_name("case.json"))["data"]["result"]
                if case.get("body") or case.get("metrics"):
                    return {**base, "caseTitle": True, **post_details(
                        case.get("body"), case.get("title"), case.get("metrics"), case.get("fetchedAt"))}
        target = self.cache / (post_id + ".details.json")
        with self.locks[int(post_id[:4], 16) % len(self.locks)], self.slots:
            saved = read_file(target)
            if saved:
                return {**base, **saved}
            try:
                details = self._post(post_id, author)[2]
            except (OSError, ValueError, TypeError, KeyError, IndexError, AttributeError):
                return base if base.get("body") else {**base, "unavailable": True}
            if not details["body"] and base.get("body"):
                details["body"] = base["body"]
            write_atomic(target, json.dumps(details).encode())
            return {**base, **details}

    def page(self, key, number):
        if not re.fullmatch(r"[0-9]{1,24}|[0-9a-f]{64}", key):
            raise ValueError("无效案例")
        meta = read_file(self.cache / (key + ".json"))
        match = POST.fullmatch(meta.get("post", ""))
        count = meta.get("imageCount")
        if not match or meta.get("kind") != "photo" or not isinstance(count, int) or not 1 <= number <= count:
            raise ValueError("页码超出图集范围")
        post_id = match[3]
        target = self.cache / f"{post_id}-{number}.webp"
        with self.locks[int(post_id[:4], 16) % len(self.locks)], self.slots:
            if target.is_file() and not target.is_symlink():
                return target
            size, image = self._local(post_id, number) or self._remote(post_id, match[1], number, count)
            if size != count:
                raise ValueError("图集页数已变化")
            self._save(target, image)
            return target


def archived_reference(root, source):
    """Use local source notes for old video projects and archived case files for photo sets."""
    work = root / ".work"
    if "/video/" in source:
        for path in work.glob("*/source/reference-analysis.json"):
            if path.resolve().is_relative_to(work.resolve()) and read_file(path).get("reference") == source:
                return path.relative_to(root).as_posix()
    match = POST.fullmatch(source)
    if match and match[2] == "photo":
        original = local_cases(root)[1].get(match[3])
        if original:
            return original[1].with_name("case.json").relative_to(root).as_posix()
    return None
