#!/usr/bin/env python3
"""Turn a digital PDF into an image-only 'scanned' PDF for OCR testing.

Rasterises each page at a chosen DPI, re-encodes as JPEG (lossy, like a real
scanner) and writes a PDF with no text layer.  Ground truth is the source PDF.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pymupdf


def make_scan(src: str, dst: str, dpi: int = 150, quality: int = 65) -> dict:
    src_doc = pymupdf.open(src)
    out = pymupdf.open()
    for page in src_doc:
        pix = page.get_pixmap(dpi=dpi, colorspace=pymupdf.csGRAY)
        img = pix.tobytes("jpeg", jpg_quality=quality)
        new = out.new_page(width=page.rect.width, height=page.rect.height)
        new.insert_image(new.rect, stream=img)
    out.set_metadata({"title": "scanned sample", "producer": "rasteriser"})
    out.save(dst, garbage=4, deflate=True)
    info = {"src": src, "dst": dst, "pages": out.page_count, "dpi": dpi, "jpeg_quality": quality,
            "text_layer_chars": sum(len(p.get_text("text").strip()) for p in out)}
    out.close()
    src_doc.close()
    return info


if __name__ == "__main__":
    src, dst = sys.argv[1], sys.argv[2]
    dpi = int(sys.argv[3]) if len(sys.argv) > 3 else 150
    print(make_scan(src, dst, dpi))
