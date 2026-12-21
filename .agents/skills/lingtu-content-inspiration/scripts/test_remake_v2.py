"""Offline verification of cover-first production gates, using local fixture images."""
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from PIL import Image, ImageCms

import remake_v2 as v2
import remake_workflow as engine


class ProductionTest(unittest.TestCase):
    def test_check_publication(self):
        plan = self.production.path("works", "sample").with_name("发布计划.md")
        plan.parent.mkdir(parents=True, exist_ok=True)
        for content in ("Body #tag", "## 正文与标签\nBody", "## 发布内容\nBody\n## 标签"):
            plan.write_text(content)
            self.assertTrue(self.production.check_publication({"id": "sample"})["valid"])
        for content in ("", " \t\n"):
            plan.write_text(content)
            with self.assertRaisesRegex(ValueError, "发布计划不能为空"):
                self.production.check_publication({"id": "sample"})
        plan.write_bytes(b"\xff")
        with self.assertRaisesRegex(ValueError, "UTF-8"):
            self.production.check_publication({"id": "sample"})
        plan.write_text("## 购物车标题\n\n## 发布内容\nBody")
        self.assertTrue(self.production.check_publication({"id": "sample"})["valid"])

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.production = v2.Production(self.root / "production")
        self.photo = self.root / "product.jpg"
        Image.new("RGB", (24, 42), "green").save(self.photo)
        for pattern in ("angles", "details", "closeups"):
            self.production.extract(dict(id=pattern, version="v1", name=pattern, fit="physical item",
                                         angle="see actual construction", style="window light", coverPrompt="overview",
                                         categories=["wearables"], structure=["hook", "detail"],
                                         followupPrompts=["similar light"], quality=["real facts"],
                                         source={"origin": "https://example.com/source", "images": [str(self.photo)]}))
        for product in ("dog", "dino"):
            self.production.product(dict(id=product, version="v1", name=product, facts=[product],
                                         locks=["green"], images=[str(self.photo)]))

    def lifecycle(self, pattern, state):
        self.production.lifecycle(dict(id=pattern, version="v1", state=state))

    def covers(self, batch="one", product="dog", variants=(("angles", 1),), specified=False, test=False):
        choices = []
        for pattern, count in variants:
            choice = dict(id=pattern, version="v1", variants=[
                dict(idea=f"Composition {i}", purpose="show construction", text="Take a closer look", prompt=f"scene {i}")
                for i in range(count)])
            if specified:
                choice["count"] = count
            choices.append(choice)
        return self.production.covers(dict(batch=batch, product=product, productVersion="v1",
                                           total=sum(n for _, n in variants), patterns=choices, test=test, study="test-study"))

    def test_local_text_request_keeps_composition_space_and_resumes_older_attempt(self):
        variant = dict(idea="安全区", purpose="看清商品", text="Look closer", productVisible=False,
                       prompt="画面上方安全区留出自然空位")
        self.production.covers(dict(batch="layout", product="dog", productVersion="v1", total=1, test=True,
                                    patterns=[dict(id="angles", version="v1", variants=[variant])]))
        staged = self.production.stage(dict(batch="layout", candidate="c001"))
        args = dict(job=staged["job"], page=1)
        engine.execute(SimpleNamespace(command="attempt", reason=None, revision_file=None, **args))
        request_args = SimpleNamespace(command="request", model="fixture", size="9:16",
                                       quality="fixture", resolution="1K", **args)
        request_path = Path(engine.execute(request_args)["requestFile"])
        saved_request = engine.read_json(request_path)
        self.assertIn(variant["prompt"], saved_request["prompt"])
        self.assertNotIn("无需预留文字区", saved_request["prompt"])
        self.assertNotIn(variant["text"], saved_request["prompt"])

        saved_request["prompt"] = saved_request["prompt"].replace("生成构图完整的画面。", "生成构图完整的画面，无需预留文字区。")
        engine.write_private(request_path, saved_request)
        original_hash = engine.sha(request_path)
        self.assertEqual(engine.execute(request_args)["requestFile"], str(request_path))
        self.assertEqual(engine.sha(request_path), original_hash)

    def finish_image(self, item, color, **metadata):
        stage = self.production.stage(item)
        job = Path(stage["job"])
        self.assertEqual(self.production.stage(item)["job"], stage["job"])
        with engine.journal(job) as (_, record):
            spec = record["plan"]["pages"][0]
            photo = job / "finished.jpg"
            Image.new("RGB", (24, 42), color).save(photo, **metadata)
            request = job / "fixture-request.json"
            engine.write_private(request, dict(prompt=spec["prompt"], model="local-fixture", size="9:16",
                                               quality="fixture", resolution="1K", n=1))
            record["pages"][0]["attempts"].append(dict(
                id="fixture", file=dict(path=str(photo), sha256=engine.sha(photo), savedPath=str(photo), layout={"font": "fixture"}, savedSha256=engine.sha(photo)),
                requestFile=str(request), submissionStartedAt=v2.now(), task={"chargedCredits": "1.0"},
                review=dict(decision="pass", imageSha256=engine.sha(photo))))
        return self.production.collect(item)["image"]

    def start(self, id_="work", batch="one"):
        return self.production.start(dict(id=id_, batch=batch, candidate="c001", name="系列", total=3,
                                          outputDir=str(self.root / "deliveries"), date="2026-12-05", outline=[
                dict(number=1, purpose="introduce"),
                dict(number=2, purpose="closer look", text="Front", prompt="front detail"),
                dict(number=3, purpose="complete", text="Back", prompt="back detail", previous=[2])]))

    def review(self, id_="work", passed=True):
        state = self.production.show({"id": id_})
        self.production.suite_review(dict(id=id_, revision=state["revision"], images=state["images"],
                                          notes="Local fixture verification", decision="pass" if passed else "rework",
                                          checks={name: passed for name in v2.SUITE_CHECKS}))
        return {k: state[k] for k in ("id", "revision", "images")}

    def test_selected_cover_is_regenerated_and_locked_after_review(self):
        self.lifecycle("angles", "enabled")
        reference = self.root / "selected.png"
        Image.new("RGB", (24, 32), "blue").save(reference)
        for visible in (False, True):
            with self.subTest(product_visible=visible):
                batch = f"selected-{visible}"
                variant = dict(idea="已选封面", purpose="场景开篇", text="", selectedCover=str(reference),
                               prompt="使用低机位和阴天漫射光", productVisible=visible)
                self.production.covers(dict(batch=batch, product="dog", productVersion="v1", total=1,
                                            patterns=[dict(id="angles", version="v1", variants=[variant])]))
                locator = dict(batch=batch, candidate="c001")
                stage = self.production.stage(locator)
                self.assertEqual(stage["mode"], "generate")
                cover_ref = next(r for r in stage["references"] if r["role"] == "selected-cover")
                self.assertEqual(engine.sha(Path(cover_ref["path"])), engine.sha(reference))
                self.assertEqual([r["role"] for r in stage["references"]],
                                 ["product", "selected-cover"] if visible else ["selected-cover"])
                plan = engine.read_json(Path(stage["job"]) / "plan.json")["pages"][0]
                self.assertNotIn("sourcePhoto", plan)
                self.assertIn(variant["prompt"], plan["prompt"])
                self.assertEqual("商品真实信息" in plan["prompt"], visible)

                args = dict(job=stage["job"], page=1)
                with engine.journal(Path(stage["job"])) as (_, job):
                    for ref in stage["references"]:
                        path = Path(ref["path"])
                        job["assets"][str(path)] = dict(url=f"https://example.com/{path.name}", sha256=engine.sha(path))
                engine.execute(SimpleNamespace(command="attempt", reason=None, revision_file=None, **args))
                request = engine.execute(SimpleNamespace(command="request", model="fixture", size="3:4",
                                                         quality="fixture", resolution="1K", **args))
                body = engine.read_json(Path(request["requestFile"]))
                self.assertEqual(len(body["image_urls"]), 2 if visible else 1)
                self.assertEqual("商品不可变特征" in body["prompt"], visible)

                source = Path(stage["job"]) / "generated.img"
                Image.new("RGB", (720, 960), "red").save(source, format="JPEG")
                with engine.journal(Path(stage["job"])) as (_, job):
                    attempt = engine.current(job["pages"][0])
                    attempt["file"] = dict(path=str(source), sha256=engine.sha(source))
                    attempt["task"] = dict(state="completed", billingState="captured", chargedCredits="1.0")
                layout = self.root / "selected-layout.json"
                report = self.root / "selected-review.json"
                engine.write_private(layout, {"blocks": []})
                composed = engine.execute(SimpleNamespace(command="compose", layout_file=layout, **args))
                engine.write_private(report, {"decision": "pass", "checks": dict.fromkeys(engine.CHECKS, True),
                                              "imageSha256": composed["imageSha256"]})
                engine.execute(SimpleNamespace(command="review", report_file=report, **args))
                self.assertEqual(self.production.collect(locator)["next"], "start")
                work = engine.read_json(Path(self.start(id_=batch, batch=batch)["work"]))
                self.assertEqual(work["cover"]["chargedCredits"], "1.0")
                self.assertEqual(work["cover"]["selectedCover"]["sha256"], engine.sha(reference))
                base = work["cover"]["baseImage"]
                self.assertEqual(base["sha256"], engine.sha(source))
                self.assertEqual(Path(base["path"]).suffix, ".jpg")
                page_two = self.production.stage({"id": work["id"], "page": 2})
                self.assertIn({"role": "continuity", "path": base["path"]}, page_two["references"])

    def start_parallel(self, graph):
        self.lifecycle("angles", "enabled")
        variant = dict(idea="hook", purpose="scene", text="", selectedCover=str(self.photo),
                       prompt="room", productVisible=False)
        self.production.covers(dict(batch="plan", product="dog", productVersion="v1", total=1,
                                    patterns=[dict(id="angles", version="v1", variants=[variant])]))
        self.production.start(dict(id="series", batch="plan", candidate="c001", name="sample",
                                   total=len(graph), outputDir=str(self.root / "output"), date="2026-12-05",
                                   outline=[dict(number=i, purpose="test", prompt="scene", text="", **spec)
                                            for i, spec in enumerate(graph, 1)]))

    def test_parallel_branches_and_targeted_rework(self):
        self.start_parallel([dict(dependsOn=deps) for deps in ([], [], [2], [1, 2], [3])] +
                            [dict(dependsOn=[2], waitOnly=[2])])
        prod = self.production
        work = dict(id="series")
        cover = dict(batch="plan", candidate="c001")
        two, three, four, five, six = [dict(**work, page=i) for i in range(2, 7)]
        first = prod.schedule(dict(**work, stageReady=True))
        self.assertEqual(first["ready"], [cover, two])
        self.assertEqual([r["role"] for r in first["staged"][1]["references"]], ["product"])
        self.assertEqual(len(prod.schedule(work)["resume"]), 2)
        with self.assertRaises(ValueError):
            prod.stage(three)
        self.finish_image(two, "green")
        self.assertIsNone(prod.show(work)["cover"])
        self.assertEqual(prod.schedule(work)["ready"], [three, six])
        self.assertEqual([r["role"] for r in prod.stage(six)["references"]], ["product"])
        self.finish_image(six, "yellow")
        self.finish_image(three, "orange")
        self.assertEqual(prod.schedule(work)["ready"], [five])
        self.finish_image(five, "brown")
        self.finish_image(cover, "blue")
        self.assertEqual(prod.schedule(work)["ready"], [four])
        self.assertEqual([r["role"] for r in prod.stage(four)["references"]].count("continuity"), 2)
        self.finish_image(four, "red")
        self.assertEqual(prod.schedule(work)["done"], list(range(1, 7)))
        self.assertEqual(prod.show(work)["status"], "awaiting-ai")
        prod.revise(dict(**work, pages=[3], reason="pose"), "rework")
        self.assertEqual(prod.schedule(work)["done"], [1, 2, 4, 6])
        self.finish_image(three, "pink")
        self.assertEqual(prod.schedule(work)["review"], [5])

    def test_submit_ready_jobs_once_in_parallel(self):
        from threading import Barrier
        self.start_parallel([dict(dependsOn=[]) for _ in range(3)])
        prod = self.production
        entries = prod.schedule(dict(id="series", stageReady=True))["staged"]
        for entry in entries:
            job = Path(entry["job"])
            with engine.journal(job) as (_, record):
                request = job / "fixture-request.json"
                engine.write_private(request, {"resolution": "1K"})
                record["pages"][0]["attempts"].append(
                    dict(phase="prepared", ref="fixture", requestFile=str(request)))
        barrier = Barrier(3, timeout=3)
        def submit(args):
            barrier.wait()
            with engine.journal(Path(args.job)) as (_, job):
                engine.current(job["pages"][0])["phase"] = "submission_started"
            return {"pages": [{"state": "processing"}], "batches": []}
        with patch.object(v2.remake_batch, "run_batch", side_effect=submit) as run:
            request = dict(id="series", operation="submit", cli="/bin/sh")
            results = prod.render(request)["items"]
            self.assertEqual([r["state"] for r in results], ["processing"]*3)
            self.assertEqual(prod.render(request)["items"], [])
            self.assertEqual(run.call_count, 3)

    def test_invalid_dependencies(self):
        with self.assertRaises(ValueError):
            self.start_parallel([dict(dependsOn=[]), dict(dependsOn=[2])])

    def test_lifecycle_and_counts(self):
        with self.assertRaisesRegex(ValueError, "已启用"):
            self.covers()
        self.lifecycle("angles", "testing")
        self.covers("testing", test=True)
        for pattern in ("angles", "details", "closeups"):
            self.lifecycle(pattern, "enabled")
        info = self.covers(variants=(("angles", 2), ("details", 2), ("closeups", 1)))
        self.assertEqual(info["counts"], [2, 2, 1])
        self.assertEqual(self.covers("two", "dino", (("angles", 1), ("details", 3)), specified=True)["counts"], [1, 3])
        self.lifecycle("angles", "disabled")
        self.production.stage({"batch": "two", "candidate": "c001"})
        with self.assertRaisesRegex(ValueError, "已启用"):
            self.covers("disabled")

    def test_batch_render_reuses_the_same_jobs(self):
        self.lifecycle("angles", "enabled")
        self.covers(variants=(("angles", 2),))
        locators = [{"batch": "one", "candidate": f"c{i:03d}"} for i in (1, 2)]
        expected = set()
        for item in locators:
            stage = self.production.stage(item)
            job = Path(stage["job"])
            expected.add(str(job))
            with engine.journal(job) as (_, record):
                request = job / "fixture-request.json"
                engine.write_private(request, {"resolution": "1K"})
                record["pages"][0]["attempts"].append(
                    {"phase": "submission_started", "ref": "fixture", "requestFile": str(request)})
        with patch.object(v2.remake_batch, "run_batch", return_value={
                "pages": [{"state": "processing"}], "batches": []}) as run:
            result = self.production.render({"items": locators, "operation": "get", "cli": "/bin/sh"})
        self.assertEqual({call.args[0].job for call in run.call_args_list}, expected)
        self.assertTrue(all(call.args[0].command == "get" for call in run.call_args_list))
        self.assertEqual([item["state"] for item in result["items"]], ["processing", "processing"])

    def test_compact_pattern_keeps_no_product_cover_and_uses_real_proof(self):
        pattern = {"id": "compact", "version": "v1", "pageSequenceSource": "suggested",
                   "spec": {"name": "场景种草", "pages": ["钩子", "种草", "证明"], "direction": "用场景引出商品"},
                   "source": {"origin": "https://example.com/cover", "images": [str(self.photo)]}}
        with self.assertRaisesRegex(ValueError, "单张来源"):
            self.production.extract({**pattern, "pageSequenceSource": "observed_page"})
        self.production.extract(pattern)
        proof = self.root / "photo.jpg"
        Image.new("RGB", (24, 42), "yellow").save(proof)
        product = self.production.product({"id": "stick", "version": "v1", "name": "防晒棒",
                    "facts": ["包装为黄色"], "locks": ["木纹底座"], "images": [str(self.photo)],
                    "evidence": [{"path": str(proof), "claim": "开盖是棒体", "source": "商品官方照片"}]})
        variant = {"idea": "抬手遮阳", "purpose": "引出海边烈日", "text": "", "prompt": "手机自拍", "productVisible": False}
        case = {"batch": "compact", "product": "stick", "productVersion": "v1", "total": 1, "test": True,
                "patterns": [{"id": "compact", "version": "v1", "variants": [variant]}]}
        self.production.covers(case)
        locator = {"batch": "compact", "candidate": "c001"}
        staged = self.production.stage(locator)
        self.assertEqual(staged["references"], [])
        args = {"job": staged["job"], "page": 1}
        engine.execute(SimpleNamespace(command="attempt", reason=None, revision_file=None, **args))
        raw = engine.execute(SimpleNamespace(command="request", model="fixture", size="4:5",
                                             quality="fixture", resolution="1K", **args))
        request = engine.read_json(raw["requestFile"])
        self.assertEqual(request["image_urls"], [])
        self.assertNotIn("木纹底座", request["prompt"])
        self.assertNotIn("包装为黄色", request["prompt"])
        self.assertIn("钩子", request["prompt"])
        cover = self.finish_image(locator, "blue")
        start = {"id": "compact-work", **locator, "name": "海边防晒", "total": 3,
                 "outputDir": str(self.production.root / "test-deliveries" / "compact"), "date": "2026-12-06",
                 "outline": [{"number": 1, "purpose": "遮阳开场"},
                             {"number": 2, "purpose": "展示防晒棒", "prompt": "手持防晒棒", "text": "海边带上它"},
                             {"number": 3, "purpose": "核对棒体", "text": "", "evidenceClaim": "开盖是棒体"}]}
        with self.assertRaisesRegex(ValueError, "人工确认"):
            self.production.start(start)
        self.production.select({"batch": "compact", "candidates": ["c001"], "decision": "confirmed"})
        self.production.start(start)
        page_two = self.production.stage({"id": start["id"], "page": 2})
        self.assertEqual([ref["role"] for ref in page_two["references"]], ["product", "continuity"])
        item = {"id": start["id"], "page": 3}
        page_three = self.production.stage(item)
        self.assertEqual(page_three["mode"], "source-photo")
        self.assertEqual(page_three["references"], [])
        with self.assertRaisesRegex(ValueError, "无需 prepare"):
            self.production.prepare(item)
        args = {"job": page_three["job"], "page": 1}
        layout = self.root / "layout.json"
        engine.write_private(layout, {"blocks": []})
        result = engine.execute(SimpleNamespace(command="compose", layout_file=layout, **args))
        report = self.root / "review.json"
        engine.write_private(report, {"decision": "pass", "checks": dict.fromkeys(engine.CHECKS, True),
                                      "imageSha256": result["imageSha256"]})
        engine.execute(SimpleNamespace(command="review", report_file=report, **args))
        self.production.collect(item)
        work = engine.read_json(self.production.path("works", start["id"]))
        evidence = work["pages"]["3"]["versions"][0]
        self.assertEqual(evidence["sourcePhoto"], product["evidence"][0])
        self.assertEqual(evidence["chargedCredits"], "0")
        self.assertEqual(work["cover"]["image"], cover)

        generated_proof = {**start, "id": "compact-generated-proof",
                           "outline": [*start["outline"][:2], {"number": 3, "purpose": "说明已核实的棒体结构",
                                                             "text": "", "prompt": "新拍构图的棒体示意"}]}
        self.production.start(generated_proof)
        generated_page = self.production.stage({"id": generated_proof["id"], "page": 3})
        self.assertEqual(generated_page["mode"], "generate")

    def test_person_rework_can_drop_cover_reference_and_keep_product(self):
        self.lifecycle("angles", "enabled")
        self.covers()
        self.finish_image({"batch": "one", "candidate": "c001"}, "blue")
        self.production.select({"batch": "one", "candidates": ["c001"], "decision": "confirmed"})
        self.start()
        self.finish_image({"id": "work", "page": 2}, "yellow")
        locator = {"id": "work", "page": 3}
        self.finish_image(locator, "red")

        self.production.revise({
            "id": "work",
            "pages": [3],
            "reason": "The pose repeats the cover",
            "edits": {"3": {"prompt": "A new side-angle action", "useCoverReference": False, "previous": []}},
        }, "rework")
        staged = self.production.stage(locator)
        self.assertEqual([ref["role"] for ref in staged["references"]], ["product"])
        plan = engine.read_json(Path(staged["job"]) / "plan.json")
        self.assertIn("A new side-angle action", plan["pages"][0]["prompt"])

    def test_cover_review_rework_rollback_and_delivery(self):
        self.lifecycle("angles", "enabled")
        self.covers()
        self.covers("two", "dino", (("angles", 3),))
        exif = Image.Exif()
        exif[270] = "AI-generated sample"
        exif[274] = 6
        profile = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
        metadata = dict(exif=exif, xmp=b"<sample>AI-generated</sample>", comment=b"AI-generated",
                        icc_profile=profile)
        for batch in ("one", "two"):
            self.finish_image({"batch": batch, "candidate": "c001"}, "red", **metadata)
        for index, color in ((2, "white"), (3, "black")):
            self.finish_image({"batch": "two", "candidate": f"c{index:03d}"}, color)
        with self.assertRaisesRegex(ValueError, "确认"):
            self.start()
        self.production.select(dict(batch="two", candidates=["c002"], decision="rejected", reason="Weak hook"))
        self.production.screen(dict(batch="two", candidates=["c002", "c003"]))
        for name, batch in (("work", "one"), ("other", "two")):
            self.production.select(dict(batch=batch, candidates=["c001"], decision="confirmed"))
            self.start(name, batch)
            self.finish_image({"id": name, "page": 2}, "yellow", **metadata)
            staged = self.production.stage({"id": name, "page": 3})
            self.assertEqual([r["role"] for r in staged["references"]], ["product", "continuity", "continuity"])
            self.finish_image({"id": name, "page": 3}, "blue")

        work_path = self.production.path("works", "work")
        source_cover = v2.read(work_path)["cover"]["image"]
        stale = self.review()
        self.review("other", passed=False)
        with self.assertRaisesRegex(ValueError, "未通过"):
            self.production.export({"id": "other"}, preview=True)
        preview = Path(self.production.export({"id": "work"}, preview=True)["directory"])
        for filename in ("01.jpg", "02.jpg"):
            with Image.open(preview / filename) as exported:
                self.assertEqual(exported.size, (42, 24))
                self.assertFalse(exported.getexif())
                self.assertNotIn("xmp", exported.info)
                self.assertNotIn("comment", exported.info)
                self.assertEqual(exported.info["icc_profile"], profile)
        cover = engine.sha(preview / "01.jpg")
        self.assertNotEqual(cover, source_cover["sha256"])
        self.assertEqual(engine.sha(v2.checked(source_cover)), source_cover["sha256"])
        self.assertTrue(self.production.export({"id": "work"}, preview=True)["reused"])
        publication = self.root / "publication.md"
        publication.write_text("## 购物车标题\nItem\n\n## 发布内容\nA look at the item\n")
        export = {"id": "work", "publication": str(publication)}
        with self.assertRaisesRegex(ValueError, "未通过"):
            self.production.export(export, preview=False)
        self.assertFalse((self.root / "deliveries").exists())
        self.production.accept({"works": [{**stale, "decision": "rework", "pages": [2], "reason": "Try closer crop"}]})
        self.finish_image({"id": "work", "page": 2}, "purple")
        self.assertTrue(self.production.show({"id": "work"})["pages"][1]["reviewNeeded"])
        with self.assertRaisesRegex(ValueError, "复核"):
            self.review()
        self.production.revise(dict(id="work", pages=[3], reason="Still matches"), "retain")
        fresh = self.review()
        with self.assertRaisesRegex(ValueError, "版本"):
            self.production.accept({"works": [stale]})
        self.production.revise(dict(id="other", pages=[2, 3], reason="Improve both"), "rework")
        self.finish_image({"id": "other", "page": 2}, "brown")
        self.finish_image({"id": "other", "page": 3}, "gray")
        other = self.review("other")
        self.production.accept({"works": [fresh, other]})
        self.production.accept({"works": [fresh, other]})  # Same batch can resume idempotently.
        def interrupt_completion(path, work):
            if work["exports"][-1].get("completedAt"):
                raise OSError("interrupted after publishing")
            engine.write_private(path, work)

        with patch.object(v2, "write", side_effect=interrupt_completion):
            with self.assertRaisesRegex(OSError, "interrupted"):
                self.production.export(export, preview=False)
        old = Path(self.production.export(export, preview=False)["directory"])
        self.assertEqual(engine.sha(old / "01.jpg"), cover)
        before_rollback = engine.sha(old / "02.jpg")
        self.production.revise(dict(id="work", pages=[2], versions={"2": 1}, reason="Prefer first crop"), "rollback")
        self.production.revise(dict(id="work", pages=[2, 3], reason="Rechecked both pages"), "retain")
        self.production.accept({"works": [self.review()]})
        new = Path(self.production.export(export, preview=False)["directory"])
        self.assertNotEqual(old, new)
        self.assertNotEqual(engine.sha(new / "02.jpg"), before_rollback)
        self.assertEqual(engine.sha(new / "02.jpg"), engine.sha(preview / "02.jpg"))
        self.assertEqual(engine.sha(old / "02.jpg"), before_rollback)
        self.assertEqual(engine.sha(new / "01.jpg"), cover)
        self.assertTrue(self.production.export(export, preview=False)["reused"])
        metrics = self.production.metrics({"study": "test-study"})
        self.assertEqual(metrics["coverApprovalRate"], 0.5)
        self.assertEqual(metrics["workApprovalRate"], 1)
        self.assertEqual(metrics["deliveredWorks"], 1)
        self.assertEqual(metrics["knownCredits"], "11.0")
        (new / "01.jpg").write_bytes(b"modified")
        with self.assertRaisesRegex(ValueError, "发生变化"):
            self.production.export(export, preview=False)


if __name__ == "__main__":
    unittest.main()
