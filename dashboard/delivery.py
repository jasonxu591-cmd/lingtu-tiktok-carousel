"""Finish a reviewed series through its existing local exporter."""

from datetime import datetime, timezone
from functools import lru_cache
import sys
from pathlib import Path
from types import SimpleNamespace


@lru_cache(maxsize=1)
def engines():
    scripts = Path(__file__).resolve().parents[1] / ".agents/skills/lingtu-content-inspiration/scripts"
    sys.path.insert(0, str(scripts))
    try:
        import remake_workflow
        import remake_v2
    finally:
        sys.path.remove(str(scripts))
    return remake_workflow, remake_v2


def export(directory, output, draft, name, day, expected, work):
    legacy, v2 = engines()
    if not work:
        with legacy.journal(directory) as (root, job):
            if job != expected or Path(job["outputDir"]).resolve() != output:
                raise ValueError("任务已更新，请刷新后再确认")
            legacy.deliver(root, job, SimpleNamespace(publication_file=draft, name=name, date=day), confirmed=True)
            job["deliveryCompletedAt"] = datetime.now(timezone.utc).isoformat(timespec="microseconds")
        return

    production = v2.Production(directory.parent.parent)
    with legacy.workflow_lock(production.root):
        current = v2.read(directory / "record.json")
        if current != expected or current.get("test") or Path(current["outputDir"]).resolve() != output:
            raise ValueError("任务已更新，请刷新后再确认")
        if v2.status(current) == "awaiting-human":
            production.accept({"works": [{"id": current["id"], "revision": current["revision"],
                                         "images": v2.images(current), "decision": "pass"}]})
        production.export({"id": current["id"], "publication": str(draft)}, preview=False, confirmed=True)
