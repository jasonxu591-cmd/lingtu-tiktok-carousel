"""One site per workbench process. Restart after changing .dashboard/site."""
from pathlib import Path


def read_site(root):
    try:
        site = (Path(root) / ".dashboard" / "site").read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        return "production"
    if site not in ("production", "development"):
        raise ValueError(".dashboard/site 只支持 production 或 development")
    return site


SITE = read_site(Path(__file__).resolve().parents[1])
DEVELOPMENT = SITE == "development"
CREATE_ORIGIN = "http://127.0.0.1:3459" if DEVELOPMENT else "https://create.ailingtu.cn"
TASK_DB = "creator-tasks-development.sqlite3" if DEVELOPMENT else "creator-tasks.sqlite3"
