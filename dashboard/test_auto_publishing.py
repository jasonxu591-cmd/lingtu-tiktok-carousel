"""Tests for local auto-publishing service and worker."""

from __future__ import annotations

import tempfile
import unittest
from unittest.mock import patch
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from PIL import Image

from auto_publishing import (
    AutoPublishingService,
    LingtuCliBridge,
    PublishingError,
    valid_automatic_product_title,
)


class CliBridgeTests(unittest.TestCase):
    def test_openapi_account_and_creator_queries(self):
        bridge = LingtuCliBridge()
        account = {"creatorId": "creator-1", "valid": True, "authSource": "TIKTOK_SHOP_CREATOR"}
        with patch.object(bridge, "request", return_value={"list": [account]}) as request:
            creator = bridge.list_accounts()[0]["creatorId"]
            request.assert_called_once_with(
                "GET", "/openapi/creatorAccount/pageList",
                query={"pageSize": 100, "pageNumber": 1, "valid": True},
            )
            base = "/openapi/tiktokshop/creatorAccount"
            query = {"creatorId": "creator-1", "pageSize": 20}
            bridge.list_products(creator, "SHOP")
            request.assert_called_with("GET", base + "/product/listByShop", query=query)
            bridge.list_products(creator, "SHOWCASE")
            request.assert_called_with(
                "GET", base + "/product/listByShowcase", query={**query, "origin": "SHOWCASE"},
            )
            bridge.search_music(creator, "winter")
            request.assert_called_with(
                "GET", base + "/music/search", query={**query, "keyword": "winter"},
            )

    def test_openapi_post_routes(self):
        bridge = LingtuCliBridge()
        with patch.object(bridge, "request", return_value={"postId": "1", "list": []}) as request:
            payload = {"creatorId": "creator-1"}
            bridge.create_post(payload)
            request.assert_called_with("POST", "/openapi/creatorPost/create", body=payload, timeout=45)
            bridge.post_detail("1")
            request.assert_called_with("GET", "/openapi/creatorPost/detail", query={"postId": "1"})
            bridge.post_records({})
            request.assert_called_with(
                "GET", "/openapi/creatorPost/pageList", query={"pageNumber": 1, "pageSize": 50},
            )


class FakeBridge:
    def __init__(self) -> None:
        self.accounts: list[dict[str, Any]] = [
            {
                "remoteAccountId": "101",
                "creatorId": "cid_shop_1",
                "username": "shop_alice",
                "authSource": "TIKTOK_SHOP_CREATOR",
                "permissions": ["PHOTO_SHOPPABLE_PERMISSION_PRODUCT", "LIVE_STREAM_PERMISSION"],
            },
            {
                "remoteAccountId": "102",
                "creatorId": "cid_biz_1",
                "username": "biz_bob",
                "authSource": "TIKTOK_BUSINESS_ACCOUNT_API",
                "permissions": ["video.publish"],
            },
        ]
        self.products: list[dict[str, str]] = [
            {"id": "pid_1", "title": "Plush Shark Hood!", "source": "SHOP"},
        ]
        self.uploaded: list[Path] = []
        self.created_payloads: list[dict[str, Any]] = []
        self.create_error: Exception | None = None
        self.detail_response: dict[str, Any] = {
            "postId": "post_999",
            "status": "SUCCESS",
            "platformPostId": "7412345678901234567",
            "publishedAt": "2026-12-20T10:00:00Z",
        }
        self.records_response: list[dict[str, Any]] = []

    def list_accounts(self) -> list[dict[str, Any]]:
        return list(self.accounts)

    def list_products(self, creator_id: str, source: str, wanted=None) -> list[dict[str, str]]:
        return [item for item in self.products if item["source"] == source]

    def search_music(self, creator_id: str, keyword: str, page_token=None, search_id=None) -> dict[str, Any]:
        return {
            "items": [
                {
                    "id": "music_1",
                    "title": f"Song {keyword}",
                    "author": "Artist",
                    "duration": "15",
                    "previewUrl": "https://cdn.example.com/preview.mp3",
                }
            ],
            "nextPageToken": None,
            "searchId": "search_1",
        }

    def upload_file(self, file_path: Path) -> str:
        self.uploaded.append(file_path)
        return str(1000 + len(self.uploaded))

    def create_post(self, payload: dict[str, Any]) -> dict[str, Any]:
        self.created_payloads.append(payload)
        if self.create_error:
            raise self.create_error
        return {"postId": "post_999", "status": "SCHEDULED"}

    def post_detail(self, post_id: str) -> dict[str, Any]:
        return dict(self.detail_response)

    def post_records(self, params: dict[str, Any]) -> list[dict[str, Any]]:
        return list(self.records_response)


class FakeIndex:
    def __init__(self, image_path: Path, plan_text: str) -> None:
        self.image_path = image_path
        self.plan_text = plan_text

    def snapshot(self) -> dict[str, Any]:
        return {
            "series": [
                {
                    "id": "series_1",
                    "name": "冬日咖啡角拆礼物-01",
                    "product": "1204-鲨鱼头套",
                    "status": "delivered",
                    "updatedAt": "2026-12-18T10:00:00Z",
                    "pages": [{"number": 1, "image": True}],
                }
            ]
        }

    def image(self, series_id: str, number: int) -> Path | None:
        return self.image_path if series_id == "series_1" and number == 1 else None

    def publication_content(self, series_id: str) -> dict[str, Any]:
        if series_id != "series_1":
            raise LookupError("not found")
        return {"text": self.plan_text}


class AutoPublishingTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.img = self.root / "01.jpg"
        Image.new("RGB", (64, 64), (240, 220, 200)).save(self.img, format="JPEG")
        self.bridge = FakeBridge()
        self.service = AutoPublishingService(self.root, bridge=self.bridge)
        self.index = FakeIndex(
            self.img,
            "## 购物车标题\n\nPlush Shark Hood\n\n## 发布内容\n\nCozy winter unboxing! #SharkHood\n",
        )

    def tearDown(self) -> None:
        self.tmp.cleanup()

    @patch("auto_publishing.review_plans")
    def test_free_form_plan(self, review):
        self.index.plan_text = "周末发布。Cozy! #winter\n商品短名 Shark Hood"
        preview = self.service.preview(self.index, ["series_1"], review=False)["items"][0]
        self.assertEqual(preview["reviewStatus"], "pending")
        self.assertEqual(preview["caption"], "")
        review.assert_not_called()
        review.return_value = {"row1": {"caption": "Cozy! #winter", "productTitle": "Shark Hood"}}
        item = self.service.preview(self.index, ["series_1"])["items"][0]
        review.assert_called_once_with({"row1": {"plan": self.index.plan_text, "product": "1204-鲨鱼头套"}})
        self.assertEqual(item["caption"], "Cozy! #winter")
        self.assertEqual(item["productTitle"], "Shark Hood")
        self.assertEqual(item["reviewStatus"], "ready")
        self.assertEqual(item["plan"], self.index.plan_text)

    @patch("auto_publishing.review_plans")
    def test_structured_plan_needs_no_review(self, review):
        item = self.service.preview(self.index, ["series_1"])["items"][0]
        self.assertEqual(item["productTitle"], "Plush Shark Hood")
        self.assertEqual(item["caption"], "Cozy winter unboxing! #SharkHood")
        self.assertEqual(item["reviewStatus"], "ready")
        review.assert_not_called()

    @patch("auto_publishing.review_plans")
    def test_unusable_review_never_pastes_raw_plan(self, review):
        self.index.plan_text = "未整理的发布备注"
        for response in ({}, {"row1": {"caption": "x" * 4001, "productTitle": "Bad!Title"}}):
            review.return_value = response
            item = self.service.preview(self.index, ["series_1"])["items"][0]
            self.assertEqual((item["caption"], item["productTitle"], item["reviewStatus"]), ("", "", "failed"))
        review.reset_mock()
        self.index.plan_text = " "
        self.assertEqual(self.service.preview(self.index, ["series_1"])["items"][0]["reviewStatus"], "missing")
        review.assert_not_called()
        self.assertFalse(valid_automatic_product_title("Bad!Title"))

    def test_account_crud_and_photo_permissions(self) -> None:
        added = self.service.save_account(
            creator_id="cid_shop_1",
            auth_source="TIKTOK_SHOP_CREATOR",
            time_zone="America/Los_Angeles",
        )
        self.assertEqual(added["account"]["username"], "shop_alice")
        self.assertEqual(self.service.list_settings()["settings"][0]["id"], added["id"])
        self.assertEqual(self.service.photo_permissions()["settingIds"], [added["id"]])

        with self.assertRaises(PublishingError) as ctx:
            self.service.save_account(
                creator_id="cid_shop_1",
                auth_source="TIKTOK_SHOP_CREATOR",
                time_zone="America/New_York",
            )
        self.assertEqual(ctx.exception.status_code, 409)

        updated = self.service.save_account(
            creator_id="cid_shop_1",
            auth_source="TIKTOK_SHOP_CREATOR",
            time_zone="America/New_York",
            account_id=added["id"],
        )
        self.assertEqual(updated["timeZone"], "America/New_York")

        self.service.delete_account(added["id"])
        self.assertEqual(self.service.list_settings()["settings"], [])

    @patch("auto_publishing.review_plans")
    def test_preview_submit_and_worker_lifecycle(self, review) -> None:
        self.index.plan_text = "Cozy winter unboxing! #SharkHood · Plush Shark Hood"
        review.return_value = {"row1": {"caption": "Cozy winter unboxing! #SharkHood", "productTitle": "Plush Shark Hood"}}
        account = self.service.save_account(
            creator_id="cid_shop_1",
            auth_source="TIKTOK_SHOP_CREATOR",
            time_zone="America/Los_Angeles",
        )
        preview = self.service.preview(self.index, ["series_1"])
        self.assertEqual(len(preview["items"]), 1)
        self.assertIsNone(preview["items"][0]["issue"])
        self.assertEqual(preview["items"][0]["caption"], "Cozy winter unboxing! #SharkHood")
        self.assertEqual(preview["items"][0]["productTitle"], "Plush Shark Hood")

        music = self.service.search_music(account["id"], "winter")
        self.assertEqual(music["items"][0]["id"], "music_1")

        scheduled_iso = (datetime.now(timezone.utc) + timedelta(hours=4)).isoformat().replace("+00:00", "Z")
        payload = {
            "accountId": account["id"],
            "requestId": "req-1",
            "tasks": [
                {
                    "seriesId": "series_1",
                    "caption": "Cozy winter unboxing! #SharkHood",
                    "productId": "pid_1",
                    "productTitle": "Edited Shark Hood",
                    "isAiGenerated": True,
                    "music": {"id": "music_1", "title": "Song winter", "author": "Artist", "duration": "15"},
                    "scheduledAt": scheduled_iso,
                }
            ],
        }
        submitted = self.service.submit(self.index, payload)
        self.assertEqual(len(submitted["items"]), 1)
        self.assertEqual(submitted["items"][0]["productTitle"], "Edited Shark Hood")
        review.assert_called_once()
        # Idempotent replay returns same record
        replayed = self.service.submit(self.index, payload)
        self.assertEqual(replayed["items"][0]["id"], submitted["items"][0]["id"])

        # Tick 1: upload and create remote post
        self.assertEqual(self.service.tick(), 1)
        self.assertEqual(len(self.bridge.uploaded), 1)
        self.assertEqual(self.bridge.created_payloads[0]["platform"], "TIKTOK_SHOP")
        self.assertEqual(self.bridge.created_payloads[0]["mediaType"], "PHOTO")

        # Tick 2: poll detail -> published
        self.assertEqual(self.service.tick(), 1)
        records = self.service.list_records()
        self.assertEqual(records["total"], 1)
        rec = records["items"][0]
        self.assertEqual(rec["status"], "published")
        self.assertEqual(rec["workUrl"], "https://www.tiktok.com/@shop_alice/photo/7412345678901234567")

    def test_uncertain_submit_and_reconcile(self) -> None:
        account = self.service.save_account(
            creator_id="cid_shop_1",
            auth_source="TIKTOK_SHOP_CREATOR",
            time_zone="America/Los_Angeles",
        )
        scheduled_dt = (datetime.now(timezone.utc) + timedelta(hours=3)).replace(microsecond=0)
        scheduled_iso = scheduled_dt.isoformat().replace("+00:00", "Z")
        scheduled_ms = int(scheduled_dt.timestamp() * 1000)

        self.bridge.create_error = PublishingError(502, "timeout", uncertain=True)
        submitted = self.service.submit(
            self.index,
            {
                "accountId": account["id"],
                "requestId": "req-uncertain",
                "tasks": [
                    {
                        "seriesId": "series_1",
                        "caption": "Uncertain post",
                        "productId": "pid_1",
                        "productTitle": "Plush Shark Hood",
                        "isAiGenerated": True,
                        "scheduledAt": scheduled_iso,
                    }
                ],
            },
        )
        record_id = submitted["items"][0]["id"]
        self.service.tick()
        self.assertEqual(self.service.list_records()["items"][0]["status"], "unknown")

        self.bridge.records_response = [
            {
                "postId": "post_recovered",
                "status": "SCHEDULED",
                "platform": "TIKTOK_SHOP",
                "creatorUsername": "shop_alice",
                "title": "Uncertain post",
                "scheduledAt": scheduled_ms,
                "productLinks": [
                    {"productId": "pid_1", "title": "Plush Shark Hood", "source": "SHOP"}
                ],
                "snapshot": {
                    "sourceFiles": [{"name": "01.jpg", "materialType": "PHOTO"}]
                },
            }
        ]
        reconciled = self.service.reconcile(record_id)
        self.assertEqual(reconciled["status"], "scheduled")


if __name__ == "__main__":
    unittest.main()
