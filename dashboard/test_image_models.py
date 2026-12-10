import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from image_models import DEFAULT_MODEL, ImageModelCatalog, fetch_available_models, model_settings, save_model, selected_model


class ImageModelsTest(unittest.TestCase):
    @patch("image_models.cli_data")
    @patch("image_models.checked_cli", return_value=("ready", "/example/lingtu"))
    def test_catalog_filters_by_ratio_and_case_insensitive_resolution(self, check, cli_data):
        cli_data.return_value = {"items": [
            {"model": "new-lowercase-model", "priced_combinations": [
                {"size": "9:16", "resolution": "1k"},
                {"size": "9:16", "resolution": "1K"},
            ]},
            {"model": "new-uppercase-model", "priced_combinations": [
                {"size": "9:16", "resolution": "1K"},
            ]},
            {"model": "incompatible-model", "priced_combinations": [
                {"size": "1:1", "resolution": "1K"},
                {"size": "9:16", "resolution": "2K"},
            ]},
        ]}

        self.assertEqual(fetch_available_models(), ["new-lowercase-model", "new-uppercase-model"])

    @patch("image_models.fetch_available_models", side_effect=[["first-model"], ["next-model"]])
    @patch("image_models.monotonic", return_value=10)
    def test_catalog_refreshes_only_after_two_hours(self, now, fetch):
        catalog = ImageModelCatalog()
        self.assertEqual(catalog.available_models(), ["first-model"])
        now.return_value = 7209
        self.assertEqual(catalog.available_models(), ["first-model"])
        fetch.assert_called_once()

        now.return_value = 7210
        self.assertEqual(catalog.available_models(), ["next-model"])
        self.assertEqual(fetch.call_count, 2)

    @patch("image_models.fetch_available_models", side_effect=[None, []])
    def test_failed_fetch_is_retried_and_successful_empty_catalog_is_cached(self, fetch):
        catalog = ImageModelCatalog()
        self.assertEqual(catalog.available_models(), [])
        self.assertEqual(catalog.available_models(), [])
        self.assertEqual(catalog.available_models(), [])
        self.assertEqual(fetch.call_count, 2)

    def test_catalog_model_stays_saved_when_the_catalog_is_unavailable(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            self.assertEqual(selected_model(root), DEFAULT_MODEL)
            save_model(root, "new-catalog-model")
            self.assertEqual(model_settings(selected_model(root), []), {
                "model": "new-catalog-model",
                "label": "new-catalog-model",
                "options": [],
            })
