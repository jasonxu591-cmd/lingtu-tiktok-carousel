import json
import tempfile
from pathlib import Path
from unittest import TestCase

from dashboard import product_models as models, storyboard, track


class ProductModels(TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.product = '测试项链'
        self.folder = self.root / '产品素材' / self.product / '来源素材/产品模型'
        self.folder.mkdir(parents=True)

    def test_legacy_and_snapshot(self):
        layer = ["product", "商品", 40, 40, 24, 32]
        sketch = dict(ratio="3:4", textBox=[3, 3, 60, 10], layers=[layer])
        self.assertEqual(storyboard.validate(sketch), sketch)
        layer.append('basic')
        page = dict(sketch=sketch, visual="近景", references="P01", copy="无", purpose="封面")
        path = self.root / 'draft.json'
        path.write_text(json.dumps(dict(theme="测试", cover="封面", pages=[page])))
        draft = track.read_draft(path, self.root, self.product)
        snapshot = draft["pages"][0]["sketch"]["layers"][0][6]
        self.assertEqual(snapshot["anchor"], "颈部")
        self.assertEqual(snapshot["shapes"], storyboard.SHAPES["cross"])
        (self.folder / 'views.json').write_text('invalid')
        image, directions, _ = storyboard.compile_page(draft["pages"][0], self.root / 'assets')
        self.assertTrue(Path(image).is_file())
        self.assertIn('项链', directions)
        snapshot["shapes"] = ['<svg>']
        with self.assertRaises(ValueError):
            track.normalize_draft(draft)

    def test_views(self):
        view = dict(id='fine', label='平铺', anchor='平放', aspect=2, shapes=['#abcdef 0,0 100,0 100,100'])
        (self.folder / 'views.json').write_text(json.dumps([view]))
        self.assertAlmostEqual(models.render(self.root, self.product, 'fine', roll=90)['aspect'], .5)
        for product in ('../', '', 'missing'):
            with self.assertRaises(ValueError):
                models.render(self.root, product)
        with self.assertRaises(ValueError):
            models.render(self.root, self.product, 'missing')

    def test_projection(self):
        def panel(color, x, y, z, size):
            return [color, [[x,y,z], [x+size,y,z], [x+size,y,z+size], [x,y,z+size]]]
        view = dict(label='灯', anchor='平放', faces=[
            panel('#ffffff', .1, -.02, .1, .2), panel('#888888', 0, 0, 0, 1)])
        model = models.project(view, 25, 15)
        wall, window = model["snapshot"]["shapes"]
        self.assertGreater(int(window[1:3], 16), int(wall[1:3], 16))
