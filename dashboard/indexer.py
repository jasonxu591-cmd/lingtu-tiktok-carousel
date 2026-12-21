"""Local, rebuildable index of slideshow deliveries and registered generation work."""
from __future__ import annotations

import logging
import filecmp
import hashlib
import json
import re
import sqlite3
from tempfile import NamedTemporaryFile
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from threading import RLock
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

if __package__:
    from . import delivery, track
else:
    import delivery
    import track

SHANGHAI = ZoneInfo("Asia/Shanghai")
SERIES_NAME = re.compile(r"^(\d{4}-\d{2}-\d{2})-(.+)-\d{2,}$")
PAGE_NAME = re.compile(r"^(\d+)\.jpe?g$", re.IGNORECASE)
MEDIA_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".img"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS batches (
    id TEXT PRIMARY KEY, product TEXT, source TEXT, target INTEGER, updated_at TEXT, created_at TEXT
);
CREATE TABLE IF NOT EXISTS series (
    id TEXT PRIMARY KEY, batch_id TEXT, product TEXT, name TEXT, day TEXT,
    status TEXT, updated_at TEXT, folder TEXT, publication TEXT, output_root TEXT,
    attention TEXT, summary TEXT, draft TEXT, archived_at TEXT, planning_input TEXT
);
CREATE TABLE IF NOT EXISTS pages (
    series_id TEXT, number INTEGER, status TEXT, image TEXT, image_root TEXT,
    image_model TEXT, image_edited INTEGER, charged_credits TEXT,
    PRIMARY KEY (series_id, number)
);
CREATE TABLE IF NOT EXISTS trashed_deliveries (
    series_id TEXT PRIMARY KEY, folder TEXT NOT NULL, trashed_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS hidden_progress (
    series_id TEXT PRIMARY KEY
);
CREATE TABLE IF NOT EXISTS hidden_remake_batches (
    batch_id TEXT PRIMARY KEY
);
CREATE TABLE IF NOT EXISTS delivery_labels (
    series_id TEXT PRIMARY KEY, label TEXT NOT NULL
);
"""


def timestamp(seconds):
    return datetime.fromtimestamp(seconds, timezone.utc).isoformat(timespec="seconds")


def file_stamp(path):
    try:
        stat = path.stat()
        return stat.st_mtime_ns, stat.st_size
    except OSError:
        return 0, 0


def archive_timestamp(folder, modified, completed_at=None):
    if isinstance(completed_at, str):
        try:
            completed = datetime.fromisoformat(completed_at.replace("Z", "+00:00"))
            if completed.tzinfo is None:
                completed = completed.replace(tzinfo=SHANGHAI)
            return completed.astimezone(timezone.utc).isoformat(timespec="microseconds")
        except (ValueError, OverflowError):
            pass
    # Older deliveries may only have a folder on disk.
    try:
        created = getattr(folder.stat(), "st_birthtime", None)
    except OSError:
        created = None
    if created is None:
        return datetime.fromisoformat(modified).isoformat(timespec="microseconds")
    return datetime.fromtimestamp(created, timezone.utc).isoformat(timespec="microseconds")


def identity(*parts):
    return hashlib.sha256(json.dumps(parts, ensure_ascii=False).encode()).hexdigest()[:32]


def location(value, relative_to):
    if not isinstance(value, str) or not value.strip() or "\x00" in value:
        return None
    try:
        path = Path(value).expanduser()
    except (OSError, RuntimeError, ValueError):
        return None
    if ".." in path.parts:
        return None
    return path if path.is_absolute() else relative_to / path


def inside(path, root):
    if not path or not root:
        return False
    try:
        return path.is_relative_to(root) and path.resolve(strict=True) == path
    except (OSError, RuntimeError, ValueError):
        return False


def public_source(value):
    if isinstance(value, str):
        try:
            url = urlsplit(value)
            if url.scheme in {"https", "http"} and url.hostname and not url.username and not url.password:
                return value
        except ValueError:
            pass
    return ""


def mapping(value):
    return value if isinstance(value, dict) else {}


def records(value):
    return [item for item in value if isinstance(item, dict)] if isinstance(value, list) else []


def positive_integer(value):
    return type(value) is int and 0 < value < 2**63


def recorded_charge(result):
    value = str(result.get("chargedCredits"))
    return value if re.fullmatch(r"[0-9]{1,12}(?:[.][0-9])?", value) else None


def public_image_model(value):
    if isinstance(value, str) and re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,99}", value):
        return value
    return None


def page_status(attempts, image, needs_composition=False):
    if not attempts:
        return "planned"
    attempt = attempts[-1]
    decision = mapping(attempt.get("review")).get("decision")
    state = mapping(attempt.get("task")).get("state")
    if decision == "rework":
        return "rework"
    if decision == "pass":
        return "passed"
    if state == "failed":
        return "failed"
    if image:
        return "review"
    if needs_composition:
        return "compose"
    if attempt.get("phase") == "batch_waiting" and attempt.get("serverBatch"):
        return {"rate_limited": "rate_limited", "unconfirmed": "unconfirmed", "blocked": "blocked"}.get(
            attempt.get("submissionStatus"), "waiting")
    if len(attempts) > 1:
        return "rework"
    if attempt.get("submissionStartedAt") or attempt.get("phase") in (
        "batch_waiting", "submission_started", "observed"
    ) or state and state != "quoted":
        return "generating"
    return "planned"


def series_status(pages):
    states = {p[1] for p in pages}
    if states & {"rework", "failed"}:
        return "rework"
    if "compose" in states:
        return "compose"
    if states & {"generating", "waiting", "rate_limited", "unconfirmed", "blocked"}:
        return "generating"
    if states & {"review", "passed"}:
        return "review"
    return "planning"


def progress_stage(status, pages):
    if status in {"delivered", "trashed"}:
        return status
    if pages and all(page[2] and page[1] in {"review", "passed", "rework"} for page in pages):
        return "review"
    return "planning" if status == "planning" else "generating"


class ReviewConflict(ValueError):
    pass


class Index:
    def __init__(self, root: Path):
        self.root = Path(root).resolve()
        self.data = self.root / ".dashboard"
        self.data.mkdir(parents=True, exist_ok=True)
        self.db = self.data / "board.sqlite"
        self.deliveries = self.root / "交付内容"
        self._lock = RLock()
        self._documents = {}
        self._images = {}
        self._digests = {}
        self._previous = None
        self._synced = None
        self._jobs = {}
        self._submission_errors = {}
        with closing(sqlite3.connect(self.db)) as conn:
            conn.executescript(SCHEMA)
            batch_columns = {row[1] for row in conn.execute("PRAGMA table_info(batches)")}
            if "created_at" not in batch_columns:
                conn.execute("ALTER TABLE batches ADD COLUMN created_at TEXT")
            columns = {row[1] for row in conn.execute("PRAGMA table_info(series)")}
            for column in ("attention", "summary", "draft", "archived_at", "planning_input"):
                if column not in columns:
                    conn.execute(f"ALTER TABLE series ADD COLUMN {column} TEXT")
            page_columns = {row[1] for row in conn.execute("PRAGMA table_info(pages)")}
            if "image_model" not in page_columns:
                conn.execute("ALTER TABLE pages ADD COLUMN image_model TEXT")
            if "image_edited" not in page_columns:
                conn.execute("ALTER TABLE pages ADD COLUMN image_edited INTEGER")

            if "charged_credits" not in page_columns:
                conn.execute("ALTER TABLE pages ADD COLUMN charged_credits TEXT")

    def _json(self, path):
        stamp = file_stamp(path)
        if not stamp[1] or path.is_symlink():
            return {}
        previous = self._documents.get(path)
        if previous and previous[0] == stamp:
            return previous[1]
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError, UnicodeError):
            # The generation workflow may be replacing the file. Retain its
            # last complete version for this scan and retry on the next one.
            return previous[1] if previous else {}
        value = value if isinstance(value, dict) else {}
        self._documents[path] = (stamp, value)
        return value

    def hide_remake_batches(self, batch_ids):
        with closing(sqlite3.connect(self.db)) as conn, conn:
            conn.executemany("INSERT OR IGNORE INTO hidden_remake_batches "
                             "SELECT id FROM batches WHERE id=?", ((key,) for key in batch_ids))

    def _valid_image(self, path, root):
        if not path or path.suffix.lower() not in MEDIA_EXTENSIONS or not inside(path, root):
            return False
        stamp = file_stamp(path)
        cached = self._images.get(path)
        if cached and cached[0] == stamp:
            return cached[1]
        try:
            with path.open("rb") as f:
                header = f.read(12)
            valid = (header.startswith(b"\xff\xd8\xff") or header.startswith(b"\x89PNG\r\n\x1a\n")
                     or (header.startswith(b"RIFF") and header[8:12] == b"WEBP"))
        except OSError:
            valid = False
        self._images[path] = (stamp, valid)
        return valid

    def _store_path(self, path):
        if path is None:
            return None
        return str(path.relative_to(self.root)) if path.is_relative_to(self.root) else str(path)

    def _image_digest(self, path):
        stamp = file_stamp(path)
        cached = self._digests.get(path)
        if cached and cached[0] == stamp:
            return cached[1]
        try:
            digest = hashlib.sha256()
            with path.open("rb") as image:
                for chunk in iter(lambda: image.read(1024 * 1024), b""):
                    digest.update(chunk)
        except OSError:
            return None
        value = digest.hexdigest()
        self._digests[path] = (stamp, value)
        return value

    def _delivered(self, folder, output, expected=None, model_sources=None):
        if not folder or folder.parent != output or not inside(folder, output) or not folder.is_dir():
            return None
        plan = folder / "发布计划.md"
        if not inside(plan, folder) or not plan.is_file() or not file_stamp(plan)[1]:
            return None
        pages = {}
        newest = file_stamp(plan)[0]
        for file in folder.iterdir():
            match = PAGE_NAME.fullmatch(file.name)
            if match:
                n = int(match[1])
                if n in pages or not self._valid_image(file, folder):
                    return None
                sources = (model_sources or {}).get(n)
                digest = self._image_digest(file) if sources else None
                model, edited, charge = sources.get(digest, (None, False, None)) if digest else (None, False, None)
                pages[n] = (n, "delivered", self._store_path(file), self._store_path(folder), model, edited, charge)
                newest = max(newest, file_stamp(file)[0])
        if not pages or sorted(pages) != list(range(1, len(pages) + 1)):
            return None
        if expected and len(pages) != expected:
            return None
        return timestamp(newest / 1e9), tuple(pages[n] for n in sorted(pages))

    def _remap(self, path):
        # Prior to the move, the project lived one level higher. Only remap
        # this project's exact former delivery root, never an arbitrary suffix.
        if path and path.is_relative_to(self.root.parent / "交付内容"):
            return self.deliveries / path.relative_to(self.root.parent / "交付内容")
        return path

    def _job_pages(self, jobdir, job, errors=None, page_number=None):
        plan = mapping(job.get("plan")) or self._json(jobdir / "plan.json")
        numbers = {}
        for item in records(plan.get("pages")):
            if positive_integer(item.get("number")):
                n = item["number"]
                numbers[n] = (n, "planned", None, None, None, False, None)
        for page in records(job.get("pages")):
            if not positive_integer(page.get("number")):
                continue
            attempts = records(page.get("attempts"))
            attempt = attempts[-1] if attempts else {}
            if errors is not None:
                task = mapping(attempt.get("task"))
                reason = attempt.get("submissionError") if attempt.get("phase") == "batch_waiting" else None
                if task.get("state") == "failed":
                    reason = task.get("message") or mapping(task.get("result")).get("failureReason")
                if isinstance(reason, str) and reason.strip():
                    errors[page_number or page["number"]] = re.sub(
                        r"https?://\S+|(?i:bearer\s+|ltak_)[^\s]+", "[已隐藏]", reason.strip())[:220]
            info = mapping(attempt.get("file"))
            image = None
            local_text = job.get("textMode") == "local"
            for key in (("savedPath",) if local_text else ("savedPath", "path")):
                candidate = location(info.get(key), jobdir)
                if self._valid_image(candidate, jobdir):
                    image = candidate
                    break
            n = page["number"]
            needs_composition = local_text and bool(info.get("path"))
            request = location(attempt.get("requestFile"), jobdir)
            model = public_image_model(self._json(request).get("model")) if image and inside(request, jobdir) else None
            task = mapping(attempt.get("task"))
            charge = recorded_charge(task) if image and task.get("billingState") == "captured" else None
            numbers[n] = (n, page_status(attempts, image, needs_composition), self._store_path(image),
                          self._store_path(jobdir) if image else None, model, False, charge)
        return tuple(numbers[n] for n in sorted(numbers))

    def _work_pages(self, directory, work, errors=None):
        root = directory.parent.parent
        pages = []
        for item in records(work.get("outline")):
            n = item.get("number")
            if not positive_integer(n):
                continue
            slot = mapping(mapping(work.get("pages")).get(str(n)))
            versions = records(slot.get("versions"))
            active = slot.get("active")
            result = mapping(work.get("cover")) if n == 1 else (
                versions[active - 1] if positive_integer(active) and active <= len(versions) else {})
            image = location(mapping(result.get("image")).get("path"), root)
            image = image if self._valid_image(image, root) else None
            model = public_image_model(mapping(result.get("parameters")).get("model")) if image else None
            edited = bool(image and result.get("correction"))
            charge = recorded_charge(result) if image else None
            pending = location(mapping(slot.get("pending")).get("job"), root)
            state = "passed" if image else "planned"
            if inside(pending, root):
                pending_pages = self._job_pages(pending, self._json(pending / "job.json"), errors, n)
                if pending_pages:
                    _, state, pending_image, _, pending_model, edited_pending, pending_charge = pending_pages[0]
                    if state == "rework" and image is None:
                        # A composed first version can be previewed with its
                        # rework status while remaining ineligible for delivery.
                        image = location(pending_image, self.root)
                        model, edited, charge = pending_model, edited_pending, pending_charge
                    if state in {"planned", "passed", "review"}:
                        state = "generating" if state != "planned" else ("rework" if image else "planned")
            elif slot.get("rework") or slot.get("reviewNeeded"):
                state = "rework"
            pages.append((n, state, self._store_path(image), self._store_path(root) if image else None, model, edited, charge))
        return tuple(sorted(pages))

    def _delivery_model_sources(self, pages, work):
        if not work:
            return {n: {self._image_digest(location(image, self.root)): (model, edited, charge)}
                    for n, _, image, _, model, edited, charge in pages if image and (model or edited or charge)}
        versions = {1: [mapping(work.get("cover"))]}
        for n, *_ in pages:
            if n != 1:
                slot = mapping(mapping(work.get("pages")).get(str(n)))
                versions[n] = records(slot.get("versions"))
        sources = {}
        for n, results in versions.items():
            for result in results:
                digest = mapping(result.get("image")).get("sha256")
                model = public_image_model(mapping(result.get("parameters")).get("model"))
                edited = bool(result.get("correction"))
                if (model or edited or recorded_charge(result)) and isinstance(digest, str):
                    sources.setdefault(n, {})[digest] = (model, edited, recorded_charge(result))
        return sources

    def _registered(self, trashed):
        batches, series, claimed, stages = {}, {}, set(), {}
        jobs = {}
        submission_errors = {}
        manifests = self.data / "batches"
        for manifest in sorted(manifests.glob("*.json")):
            if not inside(manifest, manifests):
                continue
            data = self._json(manifest)
            batch = data.get("id")
            product = data.get("product")
            target = data.get("target")
            if batch != manifest.stem or not isinstance(product, str) or not positive_integer(target):
                continue
            created = data.get("createdAt") or ""
            try:
                started = datetime.fromisoformat(created.replace("Z", "+00:00"))
                if started.tzinfo is None:
                    started = started.replace(tzinfo=SHANGHAI)
            except (ValueError, AttributeError):
                started = datetime.fromtimestamp(file_stamp(manifest)[0] / 1e9, SHANGHAI)
            day = started.astimezone(SHANGHAI).date().isoformat()
            output = self._remap(location(data.get("outputDir"), self.root))
            manifest_time = timestamp(max(started.timestamp(), file_stamp(manifest)[0] / 1e9))
            updated = manifest_time
            for entry in records(data.get("series")):
                if not isinstance(entry.get("id"), str) or entry.get("discardedAt"):
                    continue
                jobdir = location(entry.get("job"), self.root)
                key = identity("registered", batch, entry["id"])
                errors = {}
                name = entry.get("name") if isinstance(entry.get("name"), str) else entry["id"]
                attention = entry.get("attention") if isinstance(entry.get("attention"), str) else ""
                summary = entry.get("summary") if isinstance(entry.get("summary"), str) else ""
                draft_info = mapping(entry.get("draft"))
                planning_input = mapping(entry.get("planningInput"))
                pages, modified, folder, record = (), manifest_time, None, None
                completed_at = archived_at = None
                work = {}
                if jobdir and inside(jobdir, jobdir) and jobdir.is_dir():
                    work = self._json(jobdir / "record.json") if jobdir.parent.name == "works" else {}
                    if work.get("schema") == 2 and work.get("id") == jobdir.name:
                        pages = self._work_pages(jobdir, work, errors)
                        journal = jobdir / "record.json"
                        exported = next((item for item in reversed(records(work.get("exports")))
                                         if item.get("kind") == "delivery" and item.get("completedAt")), {})
                        delivery = exported.get("directory")
                        completed_at = exported.get("completedAt")
                    else:
                        work = {}
                        journal = jobdir / "job.json"
                        job = self._json(journal)
                        pages = self._job_pages(jobdir, job, errors)
                        delivery = job.get("delivery")
                        completed_at = job.get("deliveryCompletedAt")
                    draft = jobdir / "发布计划.md"
                    draft = draft if inside(draft, jobdir) and draft.is_file() and file_stamp(draft)[1] else None
                    modified = timestamp(max(started.timestamp(), *(file_stamp(p)[0] / 1e9 for p in
                                             (journal, jobdir / "plan.json", jobdir / "发布计划.md"))))
                    if work:
                        for _, state, image, *_ in pages:
                            if state == "rework" and image:
                                modified = max(modified, timestamp(file_stamp(location(image, self.root))[0] / 1e9))
                    folder = self._remap(location(delivery, self.root))
                    if folder and output and folder.parent == output:
                        if folder in claimed:
                            continue
                        claimed.add(folder)
                        record = self._delivered(folder, output, len(pages), self._delivery_model_sources(pages, work))
                    if output and (not folder or folder.parent == output):
                        stages.setdefault(output, []).extend(
                            (marker, folder) for marker in jobdir.glob(".remake-export-*/发布计划.md")
                        )
                    jobs[key] = (manifest, entry, jobdir, journal, draft, output, work)
                status = series_status(pages)
                if work and all(n == 1 or state == "planned" for n, state, *_ in pages):
                    status = "planning"
                if draft_info:
                    if not pages:
                        pages = tuple((n, "planned", None, None, None, False, None)
                                      for n, _ in enumerate(draft_info.get("pages", []), 1))
                    cover_job = location(entry.get("coverJob"), self.root)
                    if (status == "planning" or (work and not work.get("cover"))) and cover_job and cover_job.is_dir():
                        cover_journal = cover_job / "job.json"
                        cover_pages = self._job_pages(cover_job, self._json(cover_journal), errors)
                        cover = next((page for page in cover_pages if page[0] == 1), None)
                        if cover and cover[1] != "planned":
                            if status == "planning":
                                status = "generating"
                            if cover[1] in {"waiting", "rate_limited", "unconfirmed", "blocked"}:
                                pages = (cover, *(page for page in pages if page[0] != 1))
                            if cover[2] and not any(n == 1 and image for n, _, image, *_ in pages):
                                # The candidate is previewable before it is adopted by the work.
                                preview = (1, "generating", *cover[2:])
                                pages = (preview, *(page for page in pages if page[0] != 1))
                                modified = max(modified, timestamp(file_stamp(cover_journal)[0] / 1e9))
                if record:
                    archived_at = archive_timestamp(folder, record[0], completed_at)
                    modified = max(modified, record[0])
                    pages = record[1]
                    status = "delivered"
                else:
                    removed = trashed.get(key)
                    if removed and folder and self._store_path(folder) == removed[0] and not folder.exists():
                        status, pages = "trashed", ()
                        modified = max(modified, removed[1])
                        attention = ""
                    folder = None
                if errors and status not in ("delivered", "trashed"):
                    submission_errors[key] = errors
                values = (key, batch, product, name, day, status, modified, self._store_path(folder),
                          self._store_path(folder / "发布计划.md") if folder else None,
                          self._store_path(output) if folder else None, attention, summary,
                          json.dumps({**draft_info, "seriesId": entry["id"]}, ensure_ascii=False)
                          if draft_info else None, archived_at,
                          json.dumps({**planning_input, "seriesId": entry["id"],
                                      "started": bool(entry.get("planningStarted"))}, ensure_ascii=False)
                          if planning_input else None)
                series[key] = (values, pages)
                updated = max(updated, modified)
            batches[batch] = (batch, product, public_source(data.get("source")), target, updated,
                              started.astimezone(timezone.utc).isoformat())
        self._jobs = jobs
        self._submission_errors = submission_errors
        return batches, series, claimed, stages

    def _uncommitted_export(self, folder, stages):
        # deliver() finishes staging files before creating the new destination.
        # Require evidence from that specific run; names can be reused in a day.
        for marker, committed in stages:
            if not inside(marker, marker.parent) or not marker.is_file():
                continue
            try:
                stat = folder.stat()
                created = getattr(stat, "st_birthtime", stat.st_ctime)
                if created + 0.000001 < marker.stat().st_mtime:
                    continue
                if committed and committed.is_dir():
                    final = committed.stat()
                    if created > getattr(final, "st_birthtime", final.st_ctime):
                        continue
                files = [p for p in folder.iterdir() if PAGE_NAME.fullmatch(p.name)]
                if not files or not all(
                    inside(marker.parent / p.name, marker.parent)
                    and filecmp.cmp(p, marker.parent / p.name, shallow=False) for p in files
                ):
                    continue
                # An interruption can leave only a prefix of the publication.
                plan = (folder / "发布计划.md").read_bytes()
                if plan and marker.read_bytes().startswith(plan):
                    return True
            except OSError:
                continue
        return False

    def _scan(self):
        with closing(sqlite3.connect(self.db)) as conn:
            trashed = {key: (folder, when) for key, folder, when in conn.execute(
                "SELECT series_id, folder, trashed_at FROM trashed_deliveries"
            )}
        batches, series, claimed, stages = self._registered(trashed)
        for plan in self.deliveries.glob("*/*/*/发布计划.md"):
            folder = plan.parent
            if folder in claimed or not inside(folder, self.deliveries):
                continue
            match = SERIES_NAME.fullmatch(folder.name)
            output = folder.parent
            if not match or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", output.name):
                continue
            record = self._delivered(folder, output)
            if not record or self._uncommitted_export(folder, stages.get(output, ())):
                continue
            key = identity("delivery", self._store_path(folder))
            values = (key, None, output.parent.name, match[2], output.name, "delivered", record[0],
                      self._store_path(folder), self._store_path(plan), self._store_path(output), "", "", None,
                      archive_timestamp(folder, record[0]), None)
            series[key] = (values, record[1])
        return batches, series

    def sync(self):
        """Index changes atomically. An unchanged scan writes no DB rows."""
        with self._lock:
            batches, series = self._scan()
            old_batches, old_series = self._previous or ({}, {})
            if self._previous is None or batches != old_batches or series != old_series:
                with closing(sqlite3.connect(self.db)) as conn, conn:
                    if self._previous is None:
                        conn.execute("DELETE FROM pages")
                        conn.execute("DELETE FROM series")
                        conn.execute("DELETE FROM batches")
                    for key in old_batches.keys() - batches.keys():
                        conn.execute("DELETE FROM batches WHERE id=?", (key,))
                    for key in old_series.keys() - series.keys():
                        conn.execute("DELETE FROM pages WHERE series_id=?", (key,))
                        conn.execute("DELETE FROM series WHERE id=?", (key,))
                    for key, batch in batches.items():
                        if batch != old_batches.get(key):
                            conn.execute("INSERT OR REPLACE INTO batches VALUES (?,?,?,?,?,?)", batch)
                    for key, item in series.items():
                        if item != old_series.get(key):
                            values, pages = item
                            conn.execute(
                                "INSERT OR REPLACE INTO series "
                                "(id, batch_id, product, name, day, status, updated_at, folder, publication, output_root, "
                                "attention, summary, draft, archived_at, planning_input) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", values
                            )
                            conn.execute("DELETE FROM pages WHERE series_id=?", (key,))
                            conn.executemany("INSERT INTO pages (series_id,number,status,image,image_root,image_model,image_edited,charged_credits) VALUES (?,?,?,?,?,?,?,?)",
                                             [(key,) + page for page in pages])
                self._previous = (batches, series)
            self._synced = timestamp(datetime.now(timezone.utc).timestamp())

    def save_delivery_label(self, series_id, label):
        with self._lock:
            with closing(sqlite3.connect(self.db)) as conn, conn:
                if not conn.execute("SELECT 1 FROM series WHERE id=? AND status='delivered'", (series_id,)).fetchone():
                    raise LookupError("这套图文已不在交付内容中")
                if label:
                    conn.execute(
                        "INSERT INTO delivery_labels (series_id, label) VALUES (?, ?) "
                        "ON CONFLICT(series_id) DO UPDATE SET label=excluded.label", (series_id, label)
                    )
                else:
                    conn.execute("DELETE FROM delivery_labels WHERE series_id=?", (series_id,))
            return self.snapshot()

    def trash_delivery(self, series_id, updated_at, move_to_trash):
        with self._lock:
            self.sync()
            self._trash_indexed_delivery(series_id, updated_at, move_to_trash)
            self.sync()
            return self.snapshot()

    def trash_deliveries(self, entries, move_to_trash):
        with self._lock:
            self.sync()
            return self._remove_entries(entries, lambda series_id, updated_at:
                                        self._trash_indexed_delivery(series_id, updated_at, move_to_trash))

    def update_planning(self, series_ids, edit=None, expected_version=None):
        """Start planning or edit an existing draft using the batch writer lock."""
        with self._lock, track.locked_directory(self.root) as manifests:
            self.sync()
            batches = {}
            for key in series_ids:
                record = self._previous[1].get(key)
                if not record or record[0][5] != "planning":
                    raise ReviewConflict("这套图文已离开策划阶段，请刷新看板")
                batch_id = record[0][1]
                path = manifests / (track.identifier(batch_id) + ".json")
                if path not in batches:
                    if path.is_symlink():
                        raise ReviewConflict("批次记录已变更，请刷新看板")
                    batches[path] = json.loads(path.read_text(encoding="utf-8"))
                batch = batches[path]
                entry = next((item for item in records(batch.get("series"))
                              if identity("registered", batch_id, item.get("id")) == key), None)
                if not entry or entry.get("discardedAt"):
                    raise ReviewConflict("这套图文已离开策划阶段，请刷新看板")
                if edit is None:
                    try:
                        track.mark_planning(entry)
                    except ValueError as error:
                        raise ReviewConflict("这套图文当前不能开始策划，请刷新看板") from error
                else:
                    if (not entry.get("draft") or identity(entry["draft"]) != expected_version
                            or len(edit["pages"]) != len(entry["draft"]["pages"])):
                        raise ReviewConflict("策划已更新，请重新打开后编辑")
                    entry["draft"] = edit
            for path, batch in batches.items():
                track.save(path, batch)
            self.sync()
            return self.snapshot()

    def remove_progress(self, entries, move_to_trash=None):
        with self._lock, track.locked_directory(self.root) as manifests:
            self.sync()
            return self._remove_entries(entries, lambda series_id, expected:
                                        self._remove_progress_entry(series_id, expected, manifests, move_to_trash))

    def _remove_entries(self, entries, remove):
        failures = {}
        for series_id, expected in entries.items():
            try:
                remove(series_id, expected)
            except (LookupError, ValueError) as error:
                failures[series_id] = str(error)
            except OSError:
                failures[series_id] = "暂时无法移除，请重试"
        self.sync()
        return {"board": self.snapshot(), "failures": failures}

    def _remove_progress_entry(self, key, expected, manifests, move_to_trash):
        record = self._previous[1].get(key)
        if not record or record[0][5] == "trashed":
            raise LookupError("这套图文已不在任务中心中")
        values, _ = record
        status, updated_at = expected
        if (values[5], values[6]) != (status, updated_at):
            raise ValueError("图文已更新，请重新确认后再移除")
        if values[5] == "delivered":
            if move_to_trash is not None:
                raise ValueError("这套图文已交付，请在交付内容删除")
            with closing(sqlite3.connect(self.db)) as conn, conn:
                conn.execute("INSERT OR IGNORE INTO hidden_progress VALUES (?)", (key,))
            return
        manifest = manifests / (values[1] + ".json")
        if not inside(manifest, manifests):
            raise LookupError("找不到这套图文的批次记录")
        # Read the current file under the writer lock. The index may be using
        # a cached scan of a file that is temporarily unreadable.
        batch = mapping(json.loads(manifest.read_text(encoding="utf-8")))
        if batch.get("id") != values[1] or not isinstance(batch.get("series"), list):
            raise ValueError("批次记录格式不完整，请刷新后重试")
        current = next((item for item in records(batch["series"])
                        if identity("registered", values[1], item.get("id")) == key), None)
        if not current or current.get("discardedAt"):
            raise LookupError("这套图文已不在任务中心中")
        if move_to_trash is not None:
            archive_dir = manifests / ".trash"
            archive_dir.mkdir(mode=0o700, exist_ok=True)
            if not inside(archive_dir, manifests):
                raise OSError("无效的任务归档目录")
            archive = archive_dir / f"{manifest.stem}-{key}.json"
            track.save(archive, {**batch, "series": [current]})
        current["discardedAt"] = timestamp(datetime.now(timezone.utc).timestamp())
        track.save(manifest, batch)
        if move_to_trash is not None:
            try:
                move_to_trash(archive)
            except OSError:
                if archive.exists():
                    current.pop("discardedAt")
                    track.save(manifest, batch)
                    raise

    def _trash_indexed_delivery(self, series_id, updated_at, move_to_trash):
        item = self._previous[1].get(series_id)
        if not item or item[0][5] != "delivered":
            raise LookupError("这套成品已不在交付内容中")
        values, _ = item
        if values[6] != updated_at:
            raise ValueError("成品已更新，请重新确认后再移除")
        folder = location(values[7], self.root)
        if not self._local_delivery(folder) or not inside(folder, self.deliveries):
            raise ValueError("只能移除交付内容目录下的单套成品")
        if values[1] is not None:
            with closing(sqlite3.connect(self.db)) as conn, conn:
                conn.execute("INSERT OR REPLACE INTO trashed_deliveries VALUES (?,?,?)",
                             (series_id, values[7], timestamp(datetime.now(timezone.utc).timestamp())))
        try:
            move_to_trash(folder)
        except OSError:
            if folder.exists() and values[1] is not None:
                with closing(sqlite3.connect(self.db)) as conn, conn:
                    conn.execute("DELETE FROM trashed_deliveries WHERE series_id=?", (series_id,))
            raise

    def _local_delivery(self, folder):
        return bool(folder and folder.is_relative_to(self.deliveries)
                    and len(folder.relative_to(self.deliveries).parts) == 3)

    def _review(self, key, pages):
        metadata = self._jobs.get(key)
        if not metadata:
            return {}
        _, entry, _, journal, draft, output, work = metadata
        versions = {n: identity(image, file_stamp(location(image, self.root))) for n, _, image, *_ in pages if image}
        feedback = {item["page"]: item["note"] for item in records(entry.get("feedback"))
                    if positive_integer(item.get("page")) and item["page"] in versions
                    and item.get("imageVersion") == versions[item["page"]] and isinstance(item.get("note"), str)}
        current = work or self._json(journal)
        reviewed = not work or (not work.get("test") and any(
            (item.get("stage") == "ai" or
             item.get("stage") == "human" and item.get("overrideQualityReview") is True)
            and item.get("revision") == work.get("revision")
            and item.get("decision") == "pass" for item in records(work.get("reviews"))))
        unreviewed = [str(n) for n, state, image, *_ in pages if state != "passed" or not image]
        blocker = ""
        if not work and current.get("version") != 1:
            blocker = "这套图文缺少正式交付档案，无法导出。"
        elif not output or output.resolve() != output or location(current.get("outputDir"), self.root) != output:
            blocker = "交付目录未登记或与任务档案不一致。"
        elif feedback:
            blocker = "第 " + "、".join(map(str, sorted(feedback))) + " 页的修改意见尚未处理。"
        elif unreviewed:
            blocker = "第 " + "、".join(unreviewed) + " 页尚未通过质检。"
        elif not reviewed:
            blocker = "当前版本尚未通过正式的整套质检。"
        elif not draft:
            blocker = "请先保存发布计划。"
        elif work:
            # Plans written directly by an Agent bypass the editor's save check.
            try:
                delivery.engines()[1].read_publication(draft)
            except ValueError as error:
                blocker = str(error)
        return {"draft": draft, "ready": not blocker, "blocker": blocker, "feedback": feedback, "versions": versions,
                "token": identity(file_stamp(journal), file_stamp(draft) if draft else None, versions, feedback)}

    def review_series(self, key, token, action, page=None, note=""):
        with self._lock:
            self.sync()
            record = self._previous[1].get(key)
            if not record or key not in self._jobs:
                raise LookupError("这套图文已不在任务中心中")
            values, pages = record
            if action == "deliver" and values[5] == "delivered":
                return self.snapshot()
            review = self._review(key, pages)
            if progress_stage(values[5], pages) != "review" or token != review["token"]:
                raise ReviewConflict("图文状态或图片已更新，请刷新后再确认")

            manifest, entry, directory, journal, draft, output, work = self._jobs[key]
            with track.locked_directory(self.root):
                batch = self._json(manifest)
                current = next((item for item in records(batch.get("series")) if item.get("id") == entry["id"]), None)
                if current != entry:
                    raise ReviewConflict("登记信息已更新，请刷新后再确认")
                if action == "deliver":
                    if not review["ready"]:
                        raise ReviewConflict(review["blocker"])
                    delivery.export(directory, output, draft, values[3], values[4], work or self._json(journal), work)
                else:
                    if action == "discard":
                        changes = {"discardedAt": timestamp(datetime.now(timezone.utc).timestamp())}
                    else:
                        if page not in review["versions"] or not note.strip():
                            raise ReviewConflict("请选择要修改的页面并填写修改意见")
                        feedback = [item for item in records(entry.get("feedback")) if item.get("page") != page]
                        changes = {"feedback": [*feedback, {"page": page, "note": note.strip(),
                                                           "imageVersion": review["versions"][page]}]}
                    track.save(manifest, {**batch, "series": [
                        {**item, **changes} if item is current else item for item in batch["series"]]})
                try:
                    library=track.storyboard_library
                    if action=="deliver" and entry.get("draft"):
                        library.save_pattern(self.root,values[2],entry["draft"],"已交付")
                    if entry.get("draft"):
                        library.record_feedback(self.root,key,page,review["versions"].get(page),action,note)
                except (ValueError,OSError,TypeError,KeyError):
                    logging.getLogger(__name__).warning("未能写入分镜复盘记录")
            self.sync()
            return self.snapshot()

    def review_draft(self,key):
        with self._lock:
            job=self._jobs.get(key)
            if job:
                return job[1].get("draft")

    def sketch_archive(self,key,number):
        with self._lock:
            job=self._jobs.get(key)
            if job:
                return track.storyboard_library.archived(self.root,job[1],number)

    def snapshot(self):
        with self._lock, closing(sqlite3.connect(self.db)) as conn:
            hidden_remakes = {key for key, in conn.execute("SELECT batch_id FROM hidden_remake_batches")}
            hidden_progress = {key for key, in conn.execute("SELECT series_id FROM hidden_progress")}
            delivery_labels = dict(conn.execute("SELECT series_id, label FROM delivery_labels"))
            historical_summaries = self._json(self.root / "dashboard" / "series-summaries.json")
            batches = {
                row[0]: dict(id=row[0], product=row[1], source=row[2], target=row[3],
                             updatedAt=row[4], createdAt=row[5], seriesIds=[], remakeHidden=row[0] in hidden_remakes)
                for row in conn.execute("SELECT * FROM batches ORDER BY updated_at DESC, id")
            }
            series = {}
            products = {b["product"] for b in batches.values()}
            for row in conn.execute(
                "SELECT id, batch_id, product, name, day, status, updated_at, folder, publication, "
                "attention, summary, draft, archived_at, planning_input FROM series ORDER BY day DESC, updated_at DESC, name, id"
            ):
                key, batch_id, product, name, day, status, updated, folder, publication, attention, summary, draft, archived_at, planning_input = row
                series[key] = dict(id=key, batchId=batch_id, product=product, name=name, date=day,
                                   status=status, updatedAt=updated, pages=[], publication=bool(publication),
                                   folder=bool(folder), trashable=status == "delivered" and
                                   self._local_delivery(location(folder, self.root)))
                if status == "delivered" and key in hidden_progress:
                    series[key]["progressHidden"] = True
                if archived_at:
                    series[key]["archivedAt"] = archived_at
                if status == "delivered" and key in delivery_labels:
                    series[key]["label"] = delivery_labels[key]
                if attention:
                    series[key]["attention"] = attention
                if draft and status in ("review","delivered","generating") and '"sketch"' in draft:
                    series[key]["hasStoryboard"]=True
                if draft and status == "planning":
                    series[key]["draft"] = json.loads(draft)
                    series[key]["draftVersion"] = identity({name: value for name, value in series[key]["draft"].items()
                                                           if name != "seriesId"})
                if planning_input and status == "planning":
                    series[key]["planningInput"] = json.loads(planning_input)
                summary = summary or historical_summaries.get(key)
                if isinstance(summary, str) and summary.strip() and status != "trashed":
                    series[key]["summary"] = summary.strip()
                products.add(product)
                if batch_id in batches:
                    batches[batch_id]["seriesIds"].append(key)
            for key, n, status, image, model, edited, charge in conn.execute(
                "SELECT series_id, number, status, image, image_model, image_edited, charged_credits FROM pages ORDER BY series_id, number"
            ):
                page = dict(number=n, status=status, image=bool(image))
                if model:
                    page["imageModel"] = model
                if charge is not None:
                    page["chargedCredits"] = charge
                if edited:
                    page["imageEdited"] = True
                reason = self._submission_errors.get(key, {}).get(n)
                if reason:
                    page["submissionError"] = reason
                series[key]["pages"].append(page)
            for key, item in series.items():
                pages = self._previous[1].get(key, (None, ()))[1] if self._previous else ()
                item["stage"] = progress_stage(item["status"], pages)
                if item["stage"] == "planning":
                    if item.get("draft"):
                        item["stage"] = "planned"
                    elif item.get("planningInput") and not item["planningInput"]["started"]:
                        item["stage"] = "pending"
                if item["stage"] in ("review", "generating") and key in self._jobs:
                    item["seriesId"] = self._jobs[key][1]["id"]
                if item["stage"] == "review":
                    review = self._review(key, pages)
                    if review:
                        item["publication"] = bool(review["draft"])
                        item["canDeliver"] = review["ready"]
                        item["deliveryBlocker"] = review["blocker"]
                        item["reviewToken"] = review["token"]
                        for p in item["pages"]:
                            note = review["feedback"].get(p["number"])
                            if note:
                                p["feedback"] = note
            return dict(products=sorted(products), batches=list(batches.values()), series=list(series.values()),
                        syncedAt=self._synced)

    def image(self, series_id, number):
        with self._lock, closing(sqlite3.connect(self.db)) as conn:
            row = conn.execute("SELECT image,image_root FROM pages WHERE series_id=? AND number=?",
                               (series_id, number)).fetchone()
            if row and row[0]:
                path, root = (location(value, self.root) for value in row)
                if self._valid_image(path, root):
                    return path
        return None

    def folder(self, series_id):
        with self._lock, closing(sqlite3.connect(self.db)) as conn:
            row = conn.execute("SELECT folder,output_root FROM series WHERE id=?", (series_id,)).fetchone()
            if row and row[0]:
                folder, root = (location(value, self.root) for value in row)
                if inside(folder, root) and folder.is_dir():
                    return folder
        return None

    def delivery_folders(self, ids):
        with self._lock:
            self.sync()
            folders = []
            for series_id in dict.fromkeys(ids):
                item = self._previous[1].get(series_id)
                if not item or item[0][5] != "delivered":
                    raise LookupError("所选成品已变更，请刷新后重新选择")
                folder = self.folder(series_id)
                if not self._local_delivery(folder):
                    raise LookupError("所选成品目录已变更，请刷新后重新选择")
                folders.append(folder)
            return folders

    def publication(self, series_id):
        with self._lock:
            folder = self.folder(series_id)
            if folder:
                plan = folder / "发布计划.md"
                if inside(plan, folder) and plan.is_file():
                    return plan
            record = self._previous[1].get(series_id) if self._previous else None
            if record and progress_stage(record[0][5], record[1]) == "review":
                preview = self._jobs.get(series_id)
                if preview and inside(preview[4], preview[2]):
                    return preview[4]
        return None

    def publication_content(self, key):
        with self._lock:
            path = self.publication(key)
            record = self._previous[1].get(key) if self._previous else None
            editable = bool(record and key in self._jobs and progress_stage(record[0][5], record[1]) == "review")
            if not path and not editable:
                raise LookupError("发布计划尚未就绪")
            raw = path.read_bytes() if path else b""
            return {"text": raw.decode("utf-8-sig"), "version": hashlib.sha256(raw).hexdigest(), "editable": editable}

    def save_publication(self, key, version, text):
        with self._lock, track.locked_directory(self.root):
            self.sync()
            record = self._previous[1].get(key)
            if not record or key not in self._jobs:
                raise LookupError("这套图文已不在任务中心中")
            if progress_stage(record[0][5], record[1]) != "review":
                raise ReviewConflict("当前阶段无法编辑发布计划，请刷新后查看")
            if not text.strip():
                raise ReviewConflict("请填写发布计划")
            _, _, directory, _, _, _, work = self._jobs[key]
            path = directory / "发布计划.md"
            engine, v2 = delivery.engines()
            with engine.workflow_lock(directory.parent.parent if work else directory):
                self.sync()
                current = self._previous[1].get(key)
                if (not current or progress_stage(current[0][5], current[1]) != "review"
                        or self._jobs.get(key, (None, None, None))[2] != directory):
                    raise ReviewConflict("任务已更新，请刷新后再编辑")
                if not inside(directory, directory) or path.is_symlink():
                    raise ReviewConflict("发布计划文件位置已发生变化")
                raw = path.read_bytes() if path.exists() else b""
                if hashlib.sha256(raw).hexdigest() != version:
                    raise ReviewConflict("发布计划已被更新。可先复制当前编辑的内容，再取消并重新打开编辑")
                if work:
                    try:
                        v2.validate_publication(text)
                    except ValueError as error:
                        raise ReviewConflict(str(error)) from None
                stream = NamedTemporaryFile(dir=directory, prefix=".publication-", delete=False)
                temporary = Path(stream.name)
                try:
                    with stream:
                        stream.write(text.encode("utf-8"))
                    temporary.replace(path)
                finally:
                    temporary.unlink(missing_ok=True)
            self.sync()
            return self.snapshot()
