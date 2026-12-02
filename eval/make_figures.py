#!/usr/bin/env python3
"""Build the comparison figures for the report."""
from __future__ import annotations

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pymupdf
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
FIG = ROOT / "report" / "figures"
FIG.mkdir(parents=True, exist_ok=True)


def side_by_side(pdf: str, overlay: str, page_no: int, out: Path, dpi: int = 110) -> None:
    doc = pymupdf.open(pdf)
    pix = doc[page_no - 1].get_pixmap(dpi=dpi)
    orig = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
    ov = Image.open(overlay).convert("RGB")
    if ov.size != orig.size:
        ov = ov.resize(orig.size)
    gap = 24
    canvas = Image.new("RGB", (orig.width * 2 + gap, orig.height + 34), "white")
    canvas.paste(orig, (0, 34))
    canvas.paste(ov, (orig.width + gap, 34))
    d = ImageDraw.Draw(canvas)
    d.text((8, 8), f"original page {page_no}", fill="black")
    d.text((orig.width + gap + 8, 8), "detected blocks / reading order", fill="black")
    canvas.save(out)


def bar_chart(score_path: Path, out: Path) -> None:
    data = json.loads(score_path.read_text(encoding="utf-8"))
    rows = data["rows"]
    metrics = [("seq_f1", "sequence F1"), ("sent_recall", "sentence recall"), ("ngram5_recall", "5-gram recall")]
    methods = [r["method"] for r in rows]
    colors = ["#1f6feb", "#d0d7de", "#9aa4af", "#c9ccd1"]
    fig, ax = plt.subplots(figsize=(7.2, 3.4), dpi=200)
    width = 0.8 / len(metrics)
    xs = range(len(methods))
    for i, (key, label) in enumerate(metrics):
        vals = [r[key] for r in rows]
        pos = [x + i * width - 0.4 + width / 2 for x in xs]
        ax.bar(pos, vals, width=width, label=label)
    ax.set_xticks(list(xs))
    ax.set_xticklabels(["skill", "pdftotext -raw", "pdftotext -layout", "PyMuPDF text"], fontsize=8)
    ax.set_ylim(0, 1.05)
    ax.set_ylabel("score (1.0 = perfect)")
    ax.legend(fontsize=7, frameon=False, ncol=3, loc="lower right")
    ax.spines[["top", "right"]].set_visible(False)
    ax.set_title("Two-column stress case: order-sensitive fidelity", fontsize=9)
    fig.tight_layout()
    fig.savefig(out)
    plt.close(fig)


if __name__ == "__main__":
    case = ROOT / "cases" / "case-A-stress"
    side_by_side(
        str(case / "stress-2col.pdf"),
        str(case / "out-skill" / "overlay" / "page02.png"),
        2,
        FIG / "fig1_layout_page2.png",
    )
    bar_chart(ROOT / "eval" / "score-caseA.json", FIG / "fig2_order_metrics.png")
    print("figures written to", FIG)
