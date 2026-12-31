#!/usr/bin/env python3
"""에어득템 미리보기 캡처 — 저용량 JPEG(최대 폭 800px, 40~60KB)를 downloads/에 저장.

로컬 정적 서버를 이 스크립트 안에서만 잠깐 띄우고(스레드) 끝나면 닫는다(백그라운드 데몬 없음).
사용법: python3 scripts/make_previews.py [--out-dir ../../downloads]
"""
from __future__ import annotations

import argparse
import functools
import http.server
import io
import os
import socketserver
import threading
from pathlib import Path

from PIL import Image
from playwright.sync_api import sync_playwright

BASE_DIR = Path(__file__).resolve().parents[1]
DEFAULT_OUT = BASE_DIR.parents[1] / "downloads"
# 실행 환경에 미리 받아 둔 크로미움 공유 라이브러리(있으면 자동으로 LD_LIBRARY_PATH에 추가)
_LOCAL_LIB_DIRS = [
    "/workspace/tmp/pw/libs/usr/lib/x86_64-linux-gnu",
    "/workspace/tmp/sysroot/usr/lib/x86_64-linux-gnu",
]


def ensure_browser_libs() -> None:
    extra = [p for p in _LOCAL_LIB_DIRS if Path(p).is_dir()]
    if not extra:
        return
    cur = [p for p in os.environ.get("LD_LIBRARY_PATH", "").split(":") if p]
    os.environ["LD_LIBRARY_PATH"] = ":".join(extra + [p for p in cur if p not in extra])


class _Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):  # noqa: D401
        pass


def serve(directory: Path):
    handler = functools.partial(_Quiet, directory=str(directory))
    httpd = socketserver.ThreadingTCPServer(("127.0.0.1", 0), handler)
    httpd.daemon_threads = True
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    return httpd, httpd.server_address[1]


def _encode(img: Image.Image, quality: int) -> bytes:
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=quality, optimize=True, progressive=True, subsampling=2)
    return buf.getvalue()


def to_lowres_jpeg(png_bytes: bytes, out_path: Path, max_width: int = 800,
                   min_kb: int = 40, max_kb: int = 58) -> tuple[int, int, int]:
    img = Image.open(io.BytesIO(png_bytes)).convert("RGB")
    if img.width != max_width:
        h = round(img.height * max_width / img.width)
        img = img.resize((max_width, h), Image.LANCZOS)

    lo, hi = min_kb * 1024, max_kb * 1024
    chosen = None
    # 품질을 86에서 30까지 낮춰 가며 "상한 이하"가 되는 가장 높은 품질을 고른다.
    for q in range(86, 15, -2):
        data = _encode(img, q)
        chosen = (data, q, len(data))
        if len(data) <= hi:
            break
    data, q, size = chosen
    # 상한 이하로 떨어졌지만 하한(40KB)보다 작으면 품질을 조금씩 올린다.
    while size < lo and q < 92:
        q2 = min(92, q + 1)
        data2 = _encode(img, q2)
        if len(data2) > hi:
            break
        data, q, size = data2, q2, len(data2)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(data)
    return img.width, img.height, size


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", default=str(DEFAULT_OUT))
    args = ap.parse_args()
    out_dir = Path(args.out_dir)

    ensure_browser_libs()
    httpd, port = serve(BASE_DIR)
    url = f"http://127.0.0.1:{port}/index.html"
    results = []
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            # 모바일: 390x844 (DPR 2) 뷰포트 첫 화면
            m = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2,
                                    is_mobile=True, has_touch=True, locale="ko-KR")
            page = m.new_page()
            page.goto(url, wait_until="networkidle")
            page.evaluate("document.fonts.ready")
            page.wait_for_timeout(400)
            page.screenshot(path=str(BASE_DIR / "_tmp_preview_mobile.png"))
            m.close()

            # 데스크톱: 1440x1280 뷰포트 (히어로~카드 첫 줄까지)
            d = browser.new_context(viewport={"width": 1440, "height": 1280}, device_scale_factor=1.5,
                                    locale="ko-KR")
            page = d.new_page()
            page.goto(url, wait_until="networkidle")
            page.evaluate("document.fonts.ready")
            page.wait_for_timeout(400)
            page.screenshot(path=str(BASE_DIR / "_tmp_preview_desktop.png"))
            d.close()
            browser.close()
    finally:
        httpd.shutdown()
        httpd.server_close()

    for src_name, out_name in (
        ("_tmp_preview_mobile.png", "air-deuktem-preview-mobile.jpg"),
        ("_tmp_preview_desktop.png", "air-deuktem-preview-desktop.jpg"),
    ):
        src = BASE_DIR / src_name
        w, h, size = to_lowres_jpeg(src.read_bytes(), out_dir / out_name)
        results.append((out_dir / out_name, w, h, size))
        src.unlink(missing_ok=True)

    for path, w, h, size in results:
        print(f"{path} — {w}x{h}, {size/1024:.1f}KB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
