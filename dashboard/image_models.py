"""Manage the project's default image model and workbench choices."""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from threading import Lock
from time import monotonic

from cli_status import checked_cli, cli_data


DEFAULT_MODEL = "gemini-nano-banana-2.1"
CATALOG_TTL_SECONDS = 2 * 60 * 60


class ImageModelCatalog:
    def __init__(self) -> None:
        self._lock = Lock()
        self._options: list[str] = []
        self._expires_at: float | None = None

    def available_models(self) -> list[str]:
        with self._lock:
            if self._expires_at is not None and monotonic() < self._expires_at:
                return self._options

            options = fetch_available_models()
            if options is None:
                return []
            self._options = options
            self._expires_at = monotonic() + CATALOG_TTL_SECONDS
            return options


def preference_path(root: Path) -> Path:
    return root / ".dashboard" / "image-model.json"


def selected_model(root: Path) -> str:
    try:
        data = json.loads(preference_path(root).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return DEFAULT_MODEL
    model = data.get("model") if isinstance(data, dict) else None
    if not isinstance(model, str) or not model.strip():
        raise ValueError("无法读取生图模型设置")
    return model


def fetch_available_models() -> list[str] | None:
    _, cli = checked_cli()
    if cli is None:
        return None
    items = cli_data(cli, "inspiration", "images", "models").get("items")
    if not isinstance(items, list):
        return None
    eligible = (
        item["model"] for item in items
        if any(
            combo.get("size") == "9:16" and str(combo.get("resolution", "")).casefold() == "1k"
            for combo in item.get("priced_combinations", [])
        )
    )
    return list(dict.fromkeys(eligible))


def model_settings(model: str, options: list[str]) -> dict:
    return {
        "model": model,
        "label": model,
        "options": [{"value": option, "label": option} for option in options],
    }


def save_model(root: Path, model: str) -> None:
    target = preference_path(root)
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as temporary:
        name = Path(temporary.name)
    try:
        name.write_text(json.dumps({"model": model}) + "\n", encoding="utf-8")
        os.replace(name, target)
    finally:
        name.unlink(missing_ok=True)
