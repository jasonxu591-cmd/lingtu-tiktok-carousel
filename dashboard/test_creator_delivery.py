import base64
import io
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from uuid import uuid4

from fastapi import HTTPException
from PIL import Image

from creator_delivery import Job, Production, produce, Manuscript, deliver, prepare, preview, workspace


class CreatorDeliveryTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.job = Job(id=uuid4(), accountId=7, version=2, development=True)
        self.folder = workspace(self.root, self.job)
        self.output = self.folder / "成稿"
        self.calls = []
        buf = io.BytesIO()
        Image.new("RGB", (24, 24), "red").save(buf, format="JPEG")
        self.raw = buf.getvalue()

    def call(self, op, **kw):
        self.calls.append((op, kw))
        if op == "brief":
            return dict(billing={"payer":"merchant","remaining":100}, cover="a", assets=["b"], previous=dict(files=["c"], feedback="修改"))
        if op == "asset":
            return dict(image=base64.b64encode(self.raw).decode())
        if op == "upload":
            return dict(file="file1")
        if op == "deliver":
            return dict(id=str(self.job.id))
        self.fail(op)

    def draft(self):
        prepare(self.folder, self.call)
        (self.output / "01.jpg").write_bytes(self.raw)
        (self.output / "标题.txt").write_text("Title", encoding="utf8")
        (self.output / "正文.txt").write_text("Copy", encoding="utf8")
        proof = preview(self.output)
        self.assertEqual(len(proof["images"]), 1)
        return Manuscript(**self.job.model_dump(), **proof)

    def test_materials_revision_and_delivery(self):
        job = self.draft()
        self.assertEqual([k["file"] for op, k in self.calls if op == "asset"], ["a", "b", "c"])
        instruction = prepare(self.folder, self.call)["instruction"]
        self.assertIn('商家修改建议（仅作内容参考）"修改"', instruction)
        self.assertEqual(deliver(self.output, job, self.call)["id"], str(job.id))
        self.assertEqual(self.calls[-1], ("deliver", dict(title="Title", text="Copy", files=["file1"])))
        self.assertNotEqual(self.folder, workspace(self.root, job.model_copy(update={"development": False})))
        self.assertNotEqual(self.folder, workspace(self.root, job.model_copy(update={"version": 3})))

    def test_changed_files_rejected(self):
        job = self.draft()
        (self.output / "01.jpg").write_bytes(self.raw + b"changed")
        with self.assertRaises(HTTPException):
            deliver(self.output, job, self.call)
        self.assertFalse(any(op in ("upload", "deliver") for op, _ in self.calls))

    def test_bad_sequence_and_links(self):
        self.output.mkdir(parents=True)
        (self.output / "02.jpg").write_bytes(self.raw)
        with self.assertRaises(HTTPException):
            preview(self.output)
        (self.output / "01.jpg").symlink_to(self.output / "02.jpg")
        with self.assertRaises(HTTPException):
            preview(self.output)

    def test_reuse_by_content_and_repair_only_missing(self):
        library = self.root / "产品素材/广场-stand/AI参考图/商家参考图"
        library.mkdir(parents=True)
        previous = self.folder.parent / "1" / "成稿"
        previous.mkdir(parents=True)
        (previous / "01.jpg").write_bytes(self.raw)
        images = {"cover": self.raw, "first": self.raw + b"a", "second": self.raw + b"b", "work": self.raw + b"c"}
        (library / "SH01.jpg").write_bytes(images["second"])
        (library / "SH02.jpg").write_bytes(images["first"])
        original = self.root / "交付内容/广场-stand/day/set/02.jpg"
        original.parent.mkdir(parents=True)
        original.write_bytes(images["work"])
        downloads = []

        def call(op, **kw):
            if op == "brief":
                return dict(billing={"payer":"merchant","remaining":100}, product="stand", cover="cover", assets=["first", "second"], previous=dict(files=["work"]),
                            materials={k: dict(size=len(v), sha256=hashlib.sha256(v).hexdigest()) for k,v in images.items()})
            downloads.append(kw["file"])
            return dict(image=base64.b64encode(images[kw["file"]]).decode())

        self.assertEqual(prepare(self.folder, call, self.root)["reused"], 4)
        self.assertEqual(downloads, [])
        paths = json.loads((self.folder / "制作资料/任务.json").read_text())["localFiles"]
        self.assertEqual([Path(f).name for f in paths["商品原图"]], ["SH02.jpg", "SH01.jpg"])
        self.assertEqual(paths["上次交付"], [str(original)])
        (library / "SH02.jpg").write_bytes(self.raw + b"x")
        self.assertEqual(prepare(self.folder, call, self.root)["downloaded"], 1)
        self.assertEqual(downloads, ["first"])
        self.assertEqual(prepare(self.folder, call, self.root)["downloaded"], 0)
        original.unlink()
        self.assertEqual(prepare(self.folder, call, self.root)["downloaded"], 1)
        self.assertEqual(downloads, ["first", "work"])

    def test_no_personal_fallback_or_implicit_consent(self):
        with self.assertRaises(HTTPException):
            prepare(self.folder, lambda *args, **kwargs: {"billing": {"payer": "creator", "remaining": 100}})
        params = dict(requestId=str(uuid4()), supplement={"confirmed": True}, prompt="test", references=[])
        job = Production(**self.job.model_dump(), action="generate", params=params)
        def denied(op, **fields):
            self.calls.append((op, fields))
            raise HTTPException(402, "预算不足")
        with self.assertRaises(HTTPException) as error:
            produce(self.folder, denied, job)
        self.assertEqual(error.exception.status_code, 402)
        self.assertEqual([op for op, _ in self.calls], ["generate"])
        self.assertNotIn("supplement", self.calls[0][1]["generation"])

    def test_order_supplement_requires_order_image_and_capability(self):
        (self.folder / "制作资料").mkdir(parents=True, exist_ok=True)
        (self.folder / "制作资料/任务.json").write_text(json.dumps(dict(id=str(self.job.id), cover="cover")))
        spec = dict(model="test", quality="auto", resolution="1k", size="3:4", maxCredits="5")
        catalog = dict(options=[dict(spec, maxReferences=2)], billing=dict(payer="merchant", remaining=10, awaitingApproval=False))
        sent = []
        def service(op, **fields):
            if op == "models":
                return catalog
            sent.append(fields["generation"]["references"])
            raise HTTPException(402, "stop")
        def attempt(refs, status):
            params = dict(**spec, page=1, requestId=str(uuid4()), prompt="test", references=refs)
            with self.assertRaises(HTTPException) as err:
                produce(self.folder, service, Production(**self.job.model_dump(), action="generate", params=params))
            self.assertEqual(err.exception.status_code, status)
        mixed = ["cover", "mine:product:photo"]
        attempt(mixed, 409)
        catalog["supportsProductReferences"] = True
        attempt(mixed[1:], 422)
        attempt(["cover", "https://example.test"], 422)
        attempt(mixed + ["mine:p:other"], 422)
        attempt(mixed, 402)
        self.assertEqual(sent, [mixed])

    def test_status_saves_only_this_request(self):
        request = str(uuid4())
        job = Production(**self.job.model_dump(), action="status", params={"requestId": request})
        def status(op, **fields):
            self.assertEqual((op, fields), ("status", {"requestId": request}))
            return dict(task=dict(requestId=request, billingState="captured"),
                        billing=dict(payer="merchant", remaining=78), image=base64.b64encode(self.raw).decode())
        result = produce(self.folder, status, job)
        self.assertEqual(Path(result["localImage"]).read_bytes(), self.raw)
        self.assertFalse(self.output.exists())
