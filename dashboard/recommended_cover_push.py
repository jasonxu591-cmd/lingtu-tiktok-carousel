"""Transfer the selected local covers to the workspace named by a push code."""

import base64
import io
import json
import os
import re
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

from fastapi import HTTPException, Response
from PIL import Image, ImageOps

import cover_planning


TOKEN_PATTERN = r"^[2-9A-HJ-NP-Za-hj-np-z]{8}$"
MAX_COVERS = 24
MAX_IMAGE_BYTES = 256 * 1024
MAX_REFERENCE_BYTES = 10 * 1024 * 1024
MEDIA_TYPES = {"image/jpeg", "image/png", "image/webp"}


class NoRedirects(HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, message, headers, new_url):
        return None


def creative_request(action, token, **payload):
    token = token.strip().upper()
    if not re.fullmatch(TOKEN_PATTERN, token):
        raise HTTPException(400, "请输入 8 位商家分享码")
    origin = "http://127.0.0.1:3459" if os.environ.get("LINGTU_COVER_PUSH_LOCAL") == "1" else "https://create.ailingtu.cn"
    request = Request(
        origin + "/api/recommended-covers/receive",
        data=json.dumps({"action": action, "token": token, **payload}, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with build_opener(NoRedirects()).open(request, timeout=45) as remote:
            if action == "reference":
                mime = remote.headers.get_content_type()
                content = remote.read(MAX_REFERENCE_BYTES + 1)
                if mime not in MEDIA_TYPES or len(content) > MAX_REFERENCE_BYTES:
                    raise HTTPException(502, "暂时无法读取这张商品参考图")
                return Response(content, media_type=mime, headers={
                    "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff",
                })
            return json.loads(remote.read(1024 * 1024))
    except HTTPError as error:
        with error:
            try:
                detail = json.loads(error.read(4096)).get("error")
            except (ValueError, AttributeError):
                detail = None
        if error.code in {400, 403, 404, 409, 413, 429}:
            if not isinstance(detail, str) and error.code == 404:
                detail = "灵途创作的推送接口暂不可用，请检查对应服务"
            raise HTTPException(error.code, detail if isinstance(detail, str) else "灵途创作暂时无法处理本次请求") from None
        raise HTTPException(502, "灵途创作暂时不可用，请稍后重试") from None
    except (URLError, OSError, ValueError):
        raise HTTPException(502, "暂时无法连接灵途创作，请稍后重试") from None


def encode_cover(path):
    with Image.open(path, formats=["JPEG"]) as source:
        if source.width * source.height > cover_planning.MAX_PIXELS:
            raise ValueError("封面尺寸过大")
        image = ImageOps.exif_transpose(source).convert("RGB")
    image.thumbnail((1600, 1600), Image.Resampling.LANCZOS)
    for quality in (88, 76, 64, 52, 40):
        with io.BytesIO() as output:
            image.save(output, "JPEG", quality=quality, optimize=True)
            if output.tell() <= MAX_IMAGE_BYTES:
                return base64.b64encode(output.getvalue()).decode("ascii")
    raise ValueError("封面图片过大")


def send_covers(root, token, organization_name, product_name, codes):
    ordered = sorted(set(codes))
    if len(ordered) != len(codes):
        raise HTTPException(400, "同一批次不能推送重复封面")
    covers = []
    for code in ordered:
        try:
            cover = cover_planning.cover_by_code(root, code)
            image = cover_planning.cell_preview(root, cover["gridId"], cover["cell"])
            covers.append({"code": cover["code"], "jpeg": encode_cover(image)})
        except FileNotFoundError:
            raise HTTPException(404, f"找不到封面 {code}，请刷新后重试") from None
        except (OSError, ValueError, Image.DecompressionBombError):
            raise HTTPException(400, f"无法读取封面 {code}，请检查图片后重试") from None
    return creative_request("push", token, organizationName=organization_name,
                            productName=product_name, covers=covers)
