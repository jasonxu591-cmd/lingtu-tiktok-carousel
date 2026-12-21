import json
import unittest
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from PIL import Image
from dashboard import remake_previews as previews, track


class PreviewTest(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.source = "https://www.tiktok.com/@seller/photo/123"
        self.cache = previews.Previews(self.root)
        self.first = "https://p16.example.tiktokcdn.com/image.jpg"
        image = BytesIO()
        Image.new("RGB", (40, 60)).save(image, "JPEG")
        self.content = image.getvalue()

    def page(self, **props):
        item = {"id": "123", **props}
        data = {"__DEFAULT_SCOPE__": {"webapp.video-detail": {"itemInfo": {"itemStruct": item}}}}
        return b'<script id="__UNIVERSAL_DATA_FOR_REHYDRATION__">' + json.dumps(data).encode() + b'</script>'

    def test_first_image_count_and_offline_cache(self):
        page = self.page(imagePost={"images": [{"imageURL": {"urlList": [self.first]}}, {}, {}]})
        with patch.object(previews, "fetch", side_effect=[("", page), ("", self.content)]) as fetch:
            result = self.cache.get(self.source)
            self.assertEqual(result["imageCount"], 3)
            fetch.assert_called_with(self.first, media=True)
            self.assertEqual(previews.Previews(self.root).get(self.source + "?tracking=1"), result)
            self.assertEqual(fetch.call_count, 2)

    def test_gallery_order_bounds_and_offline_reuse(self):
        second = self.first.replace("image.jpg", "second.jpg")
        page = self.page(imagePost={"images": [{"imageURL": {"urlList": [url]}}
                                               for url in (self.first, second)]})
        with patch.object(previews, "fetch", side_effect=[("", page), ("", self.content), ("", self.content)]) as fetch:
            self.cache.get(self.source)
            self.assertTrue(self.cache.page("123", 1).is_file())
            path = self.cache.page("123", 2)
            fetch.assert_called_with(second, media=True)
            self.assertEqual(previews.Previews(self.root).page("123", 2), path)
            for number in (0, -1, 3):
                with self.assertRaises(ValueError):
                    self.cache.page("123", number)
            self.assertEqual(fetch.call_count, 3)

    def test_gallery_upgrades_legacy_preview_without_network(self):
        self.cache.cache.mkdir(parents=True)
        (self.cache.cache / "123.json").write_text(json.dumps({
            "kind": "photo", "imageCount": 2, "cover": "/api/remakes/covers/123",
        }))
        (self.cache.cache / "123.webp").write_bytes(self.content)
        with patch.object(previews, "fetch", side_effect=AssertionError):
            self.assertEqual(self.cache.get(self.source)["post"], self.source)

    def test_short_link_video_and_mismatched_id(self):
        video = self.page(video={"duration": 8, "cover": self.first})
        with self.assertRaises(ValueError):
            previews.parse_post(video, "987")
        with patch.object(previews, "fetch", side_effect=[
                (self.source.replace("/photo/", "/video/"), b""), ("", video), ("", self.content)]):
            result = self.cache.get("https://vt.tiktok.com/short/")
            self.assertEqual(result["kind"], "video")
            self.assertIsNone(result["imageCount"])
            with self.assertRaises(ValueError):
                self.cache.page(result["cover"].split("/")[-1], 1)

    def test_archived_case_uses_original_local_photo(self):
        directory = self.root / ".work" / "previous" / "source"
        directory.mkdir(parents=True)
        (directory / "case-01.img").write_bytes(self.content)
        (directory / "case-02.img").write_bytes(self.content)
        result = {"id": "abc", "originalUrl": self.source, "images": [{}, {}]}
        (directory / "case.json").write_text(json.dumps({"data": {"result": result}}))
        aliases, _ = previews.local_cases(self.root)
        self.assertEqual(aliases["https://create.ailingtu.cn/cases/abc"], self.source)
        with patch.object(previews, "fetch", side_effect=AssertionError):
            self.assertEqual(self.cache.get(self.source)["imageCount"], 2)
            self.assertTrue(self.cache.page("123", 2).is_file())
        (self.root / "产品素材" / "测试").mkdir(parents=True)
        key = track.register_remake(self.root, "a" * 32, "测试", self.source, 1, "")
        batch = previews.read_file(self.root / ".dashboard" / "batches" / (key + ".json"))
        self.assertEqual(batch["series"][0]["planningInput"]["sourceArchive"], ".work/previous/source/case.json")

    def test_details_reuse_post_and_keep_public_fields_only(self):
        page = self.page(imagePost={"images": [{"imageURL": {"urlList": [self.first]}}], "title": "Title"},
                         desc="Hello #tag", stats={"playCount": "102", "diggCount": 0, "other": 12})
        with patch.object(previews, "fetch", side_effect=[("", page), ("", self.content)]) as fetch:
            self.cache.get(self.source)
            details = self.cache.details(self.source)
            self.assertEqual(details["metrics"], {"views": 102, "likes": 0})
            self.assertEqual(details["title"], "Title")
            self.assertEqual(details["body"], "Hello #tag")
            self.assertNotIn(self.first, json.dumps(details))
            self.assertEqual(previews.Previews(self.root).details(self.source), details)
            self.assertEqual(fetch.call_count, 2)

    def test_video_details_offline_with_legacy_cover(self):
        source = self.source.replace("/photo/", "/video/")
        directory = self.root / ".work" / "old" / "source"
        directory.mkdir(parents=True)
        (directory / "reference-analysis.json").write_text(json.dumps({
            "reference": source, "description": "Caption #tag", "files": ["private"],
        }))
        (directory / "reference.mp4").write_bytes(b"video")
        self.cache.cache.mkdir(parents=True)
        (self.cache.cache / "123.json").write_text(json.dumps({"kind": "video"}))
        (self.cache.cache / "123.webp").write_bytes(self.content)
        with patch.object(previews, "fetch", side_effect=OSError):
            details = self.cache.details(source)
            self.assertEqual(details["video"], "/api/remakes/videos/123")
            self.assertEqual(details["body"], "Caption #tag")
            self.assertNotIn("files", details)
            self.assertFalse(details["metrics"])

    def test_reject_untrusted_redirects_and_image_hosts(self):
        for url in ("https://tiktok.com.example.org/", "http://127.0.0.1/", "https://fake@www.tiktok.com/"):
            with self.assertRaises(ValueError):
                previews.check_url(url, False)
        with self.assertRaises(ValueError):
            previews.check_url("https://cdn.tiktokcdn.com.fake.net/a", True)
