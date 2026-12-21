"""Check the public carousel release without sending local project information."""

import json
import re
from pathlib import Path
from threading import Lock
from time import monotonic
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, Request, build_opener

REPO = "jasonxu591-cmd/lingtu-tiktok-carousel"
RELEASES = f"https://github.com/{REPO}/releases"
TAG = r"V[0-9]{1,8}\.[0-9]{1,8}(?:\.[0-9]{1,8})?"


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def latest():
    opener = build_opener(NoRedirect)
    try:
        with opener.open(f"https://api.github.com/repos/{REPO}/releases/latest", timeout=5) as response:
            return json.load(response)
    except (OSError, ValueError):
        # The anonymous API can be rate limited. Only accept this repository's tag URL.
        try:
            with opener.open(Request(f"{RELEASES}/latest", method="HEAD"), timeout=5):
                return None
        except HTTPError as error:
            with error:
                location = error.headers.get("Location", "")
                if 300 <= error.code < 400 and location.startswith(f"{RELEASES}/tag/"):
                    return {"tag_name": location[len(RELEASES) + 5:]}
                return None


def version(tag):
    parts = tuple(map(int, tag[1:].split(".")))
    return parts if len(parts) == 3 else (*parts, 0)


def update_info(current, release):
    if not isinstance(release, dict) or release.get("draft") or release.get("prerelease"):
        return None
    tag = release.get("tag_name")
    if not isinstance(tag, str) or not re.fullmatch(TAG, tag) or version(tag) <= version(current):
        return None
    notes = []
    body = release.get("body")
    if isinstance(body, str):
        for line in body.splitlines():
            if line.startswith(("- ", "* ")):
                note = re.sub(r"\[([^]]+)\]\([^)]+\)", r"\1", line[2:])
                notes.append(note.replace("**", "").replace("`", "")[:180])
                if len(notes) == 3:
                    break
    return {"current": current, "tag": tag, "notes": notes, "url": f"{RELEASES}/tag/{tag}"}


def create_update_check(root: Path):
    lock = Lock()
    expires = 0
    cached = None

    def check():
        nonlocal cached, expires
        with lock:
            if monotonic() < expires:
                return cached
            cached = None
            try:
                package = root / "dashboard" / "web" / "package.json"
                metadata = json.loads(package.read_text(encoding="utf-8"))
                value = metadata.get("version") if isinstance(metadata, dict) else None
                if isinstance(value, str) and re.fullmatch(TAG[1:], value):
                    current = "V" + (value[:-2] if value.count(".") == 2 and value.endswith(".0") else value)
                    cached = update_info(current, latest())
            except (OSError, ValueError):
                expires = monotonic() + 900
            else:
                expires = monotonic() + 6 * 3600
            return cached

    return check
