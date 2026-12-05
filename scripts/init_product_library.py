#!/usr/bin/env python3
"""用项目工作流中的模板初始化产品图库。"""

import argparse
import json
import os
from pathlib import Path
import re
from tempfile import NamedTemporaryFile


WORKFLOW = Path(__file__).resolve().parents[1] / "工作流.md"


def read_template(workflow, heading, language):
    pattern = rf"^#### {heading}\n(?:(?!^#{{1,4}} ).)*?^```{language}\n(.*?)^```$"
    block = re.search(pattern, workflow, re.M | re.S)
    if block:
        return block[1]
    raise ValueError(f"《工作流》缺少「{heading}」中的 {language} 模板")


def create_once(path, contents):
    # Publish the complete template only if the destination is still absent.
    with NamedTemporaryFile(dir=path.parent, mode="w", encoding="utf-8",
                            prefix=".init-library-", delete=False) as stream:
        stage = Path(stream.name)
        try:
            stream.write(contents)
            stream.close()
            try:
                os.link(stage, path)
            except FileExistsError:
                if not path.is_file():
                    raise
                return False
        finally:
            stage.unlink()
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("product_dir", type=Path, metavar="PRODUCT_DIR")
    product = parser.parse_args().product_dir.expanduser().resolve()
    try:
        if len(product.name.splitlines()) != 1:
            raise ValueError("产品目录名应为单行文本")
        workflow = WORKFLOW.read_text(encoding="utf-8")
        catalog = read_template(workflow, "素材清单模板", "markdown")
        index = json.loads(read_template(workflow, "素材索引模板", "json"))
        index["product"] = product.name

        gallery = product / "AI参考图"
        gallery.mkdir(parents=True, exist_ok=True)
        (product / "来源素材").mkdir(exist_ok=True)
        templates = {
            product / "产品素材清单.md": catalog.replace("<产品目录名>", product.name),
            gallery / "素材索引.json": json.dumps(index, ensure_ascii=False, indent=2) + "\n",
        }
        for path, contents in templates.items():
            result = "已创建" if create_once(path, contents) else "沿用现有文件"
            print(f"{result} {path.relative_to(product)}")
    except (OSError, ValueError) as error:
        parser.exit(1, f"初始化失败：{error}\n")


if __name__ == "__main__":
    main()
