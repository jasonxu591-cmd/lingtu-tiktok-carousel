import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from image_models import ImageModelCatalog, fetch_available_models, model_settings, save_model, selected_spec


class ImageModelsTest(unittest.TestCase):
    @patch("image_models.checked_cli", return_value=("ready", "/example/lingtu"))
    @patch("image_models.cli_data")
    def test_online_mode_separate_from_saved_spec(self, cli_data, check):
        combo = dict(priceTier="economy", size="9:16", resolution="1K", priceCreditsPerImage="8.5")
        cli_data.return_value = {"items": [
            dict(model=mode, billingMode=mode, priced_combinations=[combo])
            for mode in ("fixed", "usage", "unknown", "invalid")
        ]}
        choices = fetch_available_models("economy")
        self.assertEqual([row.get("billingMode") for row in choices], ["fixed", "usage", "unknown", None])
        self.assertTrue(all("billingMode" not in row["spec"] for row in choices))

    @patch("image_models.checked_cli", return_value=("ready", "/example/lingtu"))
    @patch("image_models.cli_data")
    def test_numeric_price_order_with_stable_ties_and_unknown_prices_last(self, cli_data, check):
        combo = {"priceTier": "economy", "size": "9:16", "resolution": "1k"}
        cli_data.return_value = {"items": [
            {"model": "first", "priced_combinations": [
                dict(combo, quality="high", priceCreditsPerImage="12.4"),
                dict(combo, quality="low", priceCreditsPerImage="6.8"),
            ]},
            {"model": "missing", "priced_combinations": [combo]},
            {"model": "second", "priced_combinations": [dict(combo, priceCreditsPerImage=6.8)]},
            {"model": "invalid", "priced_combinations": [dict(combo, priceCreditsPerImage="NaN")]},
        ]}
        options = fetch_available_models("economy")
        self.assertEqual([o["spec"]["model"] for o in options], ["first", "second", "first", "missing", "invalid"])
        self.assertEqual(options[0]["spec"]["quality"], "low")

    @patch("image_models.cli_data")
    @patch("image_models.checked_cli", return_value=("ready", "/example/lingtu"))
    def test_catalog_filters_by_ratio_and_case_insensitive_resolution(self, check, cli_data):
        cli_data.return_value = {"items": [
            {"model": "new-lowercase-model", "priced_combinations": [
                {"priceTier": "economy", "size": "9:16", "resolution": "1k"},
                {"priceTier": "economy", "size": "9:16", "resolution": "1K"},
            ]},
            {"model": "new-uppercase-model", "priced_combinations": [
                {"priceTier": "economy", "size": "9:16", "resolution": "1K"},
            ]},
            {"model": "incompatible-model", "priced_combinations": [
                {"priceTier": "economy", "size": "1:1", "resolution": "1K"},
                {"priceTier": "economy", "size": "9:16", "resolution": "2K"},
            ]},
        ]}

        self.assertEqual([o["spec"]["model"] for o in fetch_available_models("economy")], ["new-lowercase-model", "new-uppercase-model"])

    @patch("image_models.fetch_available_models", side_effect=[["first-model"], ["next-model"]])
    @patch("image_models.monotonic", return_value=10)
    def test_catalog_refreshes_only_after_two_hours(self, now, fetch):
        catalog = ImageModelCatalog()
        self.assertEqual(catalog.available_models("economy"), ["first-model"])
        now.return_value = 7209
        self.assertEqual(catalog.available_models("economy"), ["first-model"])
        fetch.assert_called_once()

        now.return_value = 7210
        self.assertEqual(catalog.available_models("economy"), ["next-model"])
        self.assertEqual(fetch.call_count, 2)

    @patch("image_models.fetch_available_models", side_effect=[None, []])
    def test_failed_fetch_is_retried_and_successful_empty_catalog_is_cached(self, fetch):
        catalog = ImageModelCatalog()
        self.assertIsNone(catalog.available_models("economy"))
        self.assertEqual(catalog.available_models("economy"), [])
        self.assertEqual(catalog.available_models("economy"), [])
        self.assertEqual(fetch.call_count, 2)

    @patch("image_models.fetch_available_models", return_value=[])
    def test_first_run_and_legacy_preferences(self, fetch):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            catalog = ImageModelCatalog()
            settings = model_settings(selected_spec(root), catalog)
            self.assertEqual(settings["current"], {
                "model": "gpt-image-2.6-sunburst-fixed", "quality": "auto", "priceTier": "economy",
            })
            fetch.assert_called_once_with("economy")
            for spec, tier in [
                ({"model": "gemini-nano-banana-2.1"}, "balanced"),
                ({"model": "gpt-image-2.6-flare", "quality": "low", "priceTier": "economy"}, "economy"),
            ]:
                save_model(root, spec)
                settings = model_settings(selected_spec(root), catalog)
                self.assertEqual(settings["current"], spec)
                self.assertEqual(settings["tier"], tier)

    def test_catalog_model_stays_saved_when_the_catalog_is_unavailable(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            spec = {"model": "new-catalog-model"}
            save_model(root, spec)
            with patch("image_models.fetch_available_models", return_value=None) as fetch:
                settings = model_settings(selected_spec(root), ImageModelCatalog())
                fetch.assert_called_once_with("economy")
                self.assertEqual(settings["current"], spec)
                self.assertIsNone(settings["options"])

    @patch("image_models.checked_cli", return_value=("ready", "/example/lingtu"))
    @patch("image_models.cli_data")
    def test_separate_tier_queries_and_cache(self, cli_data, check):
        def response(*args):
            return {"items": [{"model": "shared", "priced_combinations": [
                {"size": "9:16", "resolution": "1k", "quality": "auto", "priceTier": args[-1]},
            ]}]}
        cli_data.side_effect = response
        catalog = ImageModelCatalog()
        spec = {"model": "shared", "quality": "auto", "priceTier": "quality"}
        for tier in ("quality", "economy", "balanced", "quality"):
            settings = model_settings(spec, catalog, None if tier == "quality" else tier)
            self.assertEqual(settings["current"], spec)
            self.assertEqual(settings["options"][0]["spec"]["priceTier"], tier)
        self.assertEqual([call.args for call in cli_data.call_args_list], [
            ("/example/lingtu", "inspiration", "images", "models", "--price-tier", tier)
            for tier in ("quality", "economy", "balanced")
        ])

    @patch("image_models.checked_cli", return_value=("ready", "/example/lingtu"))
    @patch("image_models.cli_data")
    def test_unexpected_tier_is_not_used(self, cli_data, check):
        cli_data.return_value = {"items": [{"model": "shared", "priced_combinations": [
            {"size": "9:16", "resolution": "1k", "priceTier": "quality"},
        ]}]}
        self.assertIsNone(fetch_available_models("economy"))
