"""Manage the project's default image model and workbench choices."""

from __future__ import annotations

import json
import math
import os
import tempfile
from pathlib import Path
from threading import Lock
from time import monotonic
from typing import Literal

from cli_status import checked_cli, cli_data


DEFAULT_MODEL = "gpt-image-2.6-sunburst-fixed"
PriceTier = Literal["economy", "balanced", "quality"]
TIERS = {"economy": "费用优先", "balanced": "均衡", "quality": "效果优先"}
CATALOG_TTL_SECONDS = 2 * 60 * 60


class ImageModelCatalog:
    def __init__(self) -> None:
        self._locks = {tier: Lock() for tier in TIERS}
        self._cache: dict[str, tuple[float, list[dict]]] = {}

    def available_models(self, tier: PriceTier) -> list[dict] | None:
        with self._locks[tier]:
            cached = self._cache.get(tier)
            if cached and monotonic() < cached[0]:
                return cached[1]
            options = fetch_available_models(tier)
            if options is not None:
                self._cache[tier] = (monotonic() + CATALOG_TTL_SECONDS, options)
            return options


def preference_path(root: Path) -> Path:
    return root / ".dashboard" / "image-model.json"


def selected_spec(root: Path) -> dict:
    try:
        data = json.loads(preference_path(root).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"model": DEFAULT_MODEL, "quality": "auto", "priceTier": "economy"}
    model = data.get("model") if isinstance(data, dict) else None
    if not isinstance(model, str) or not model.strip():
        raise ValueError("无法读取生图模型设置")
    spec = {"model": model}
    for key in ("quality", "priceTier"):
        if key in data:
            if not isinstance(data[key], str) or not data[key].strip():
                raise ValueError("无法读取生图模型设置")
            spec[key] = data[key]
    return spec


def credits_per_image(option: dict) -> float:
    try:
        credits = float(option["credits"])
    except (TypeError, ValueError):
        return math.inf
    return credits if math.isfinite(credits) and credits >= 0 else math.inf


def fetch_available_models(tier: PriceTier) -> list[dict] | None:
    _, cli = checked_cli()
    if cli is None:
        return None
    catalog = cli_data(cli, "inspiration", "images", "models", "--price-tier", tier)
    items = catalog.get("items")
    if not isinstance(items, list):
        return None
    options = []
    seen = set()
    for item in items:
        for combo in item.get("priced_combinations", []):
            if combo.get("size") != "9:16" or str(combo.get("resolution", "")).lower() != "1k":
                continue
            # Reject an unexpected catalog instead of presenting the wrong price tier.
            if combo.get("priceTier") != tier:
                return None
            key = (item["model"], combo.get("quality"))
            if key in seen:
                continue
            seen.add(key)
            spec = {"model": item["model"], "priceTier": tier}
            if combo.get("quality"):
                spec["quality"] = combo["quality"]
            option = {"spec": spec, "credits": combo.get("priceCreditsPerImage")}
            if item.get("billingMode") in ("fixed", "usage", "unknown"):
                option["billingMode"] = item["billingMode"]
            options.append(option)
    options.sort(key=credits_per_image)
    return options


def model_settings(spec: dict, catalog: ImageModelCatalog, tier: PriceTier | None = None) -> dict:
    # A legacy model ID alone cannot identify its quality or price tier.
    initial = "balanced" if spec["model"] == "gemini-nano-banana-2.1" else "economy"
    selected = tier or spec.get("priceTier", initial)
    if selected not in TIERS:
        selected = initial
    return {
        "current": spec,
        "tier": selected,
        "tiers": [{"value": value, "label": label} for value, label in TIERS.items()],
        "options": catalog.available_models(selected),
    }


def save_model(root: Path, spec: dict) -> None:
    target = preference_path(root)
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as temporary:
        name = Path(temporary.name)
    try:
        name.write_text(json.dumps(spec) + "\n", encoding="utf-8")
        os.replace(name, target)
    finally:
        name.unlink(missing_ok=True)
