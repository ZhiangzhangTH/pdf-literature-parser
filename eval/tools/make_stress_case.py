#!/usr/bin/env python3
"""Build a two-column stress-test PDF with a known ground truth.

The fixture mimics a frame-based producer that writes text line by line across
both columns (common for InDesign/Word exports), which is the layout that makes
naive content-stream extraction splice columns together.  Every string is
recorded in ground_truth.json so reading order and cells can be scored exactly.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pymupdf

W, H = 612.0, 792.0
MARGIN_L, MARGIN_R = 54.0, 558.0
COL_GAP = 20.0
COL_W = (MARGIN_R - MARGIN_L - COL_GAP) / 2
COL_X = [MARGIN_L, MARGIN_L + COL_W + COL_GAP]
FONTS = {
    "r": r"C:\Windows\Fonts\times.ttf",
    "b": r"C:\Windows\Fonts\timesbd.ttf",
    "i": r"C:\Windows\Fonts\timesi.ttf",
    "s": r"C:\Windows\Fonts\arial.ttf",
}
_font_cache: dict[str, pymupdf.Font] = {}


def font(kind: str) -> pymupdf.Font:
    if kind not in _font_cache:
        _font_cache[kind] = pymupdf.Font(fontfile=FONTS[kind])
    return _font_cache[kind]


def width_of(text: str, kind: str, size: float) -> float:
    return font(kind).text_length(text, fontsize=size)


def wrap(text: str, kind: str, size: float, max_w: float) -> list[str]:
    words = text.split()
    lines, cur = [], ""
    for w in words:
        trial = (cur + " " + w).strip()
        if width_of(trial, kind, size) <= max_w or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def put(page, x, y, text, kind="r", size=10.0, color=(0, 0, 0), align="left", width=None):
    w = width_of(text, kind, size)
    if align == "center":
        x = x + ((width if width is not None else w) - w) / 2
    elif align == "right":
        x = x + (width if width is not None else 0) - w
    page.insert_text((x, y), text, fontname="F_" + kind, fontfile=FONTS[kind], fontsize=size, color=color)
    return w


def draw_paragraph(page, x, y, text, size=9.5, kind="r", max_w=COL_W, leading=11.6):
    lines = wrap(text, kind, size, max_w)
    for i, line in enumerate(lines):
        put(page, x, y, line, kind, size)
        y += leading
    return y, lines


def build_ops(paragraphs, x, y, size=9.5, max_w=COL_W, leading=11.6, para_gap=5.0):
    """Lay out a column into (y, x, text, kind, size) ops."""
    ops = []
    for txt, role in paragraphs:
        if role == "heading":
            ops.append((y, x, txt, "b", 11.0))
            y += 17
        elif role == "heading2":
            ops.append((y, x, txt, "b", 9.8))
            y += 15
        else:
            for line in wrap(txt, "r", size, max_w):
                ops.append((y, x, line, "r", size))
                y += leading
            y += para_gap
    return ops, y


def draw_interleaved(page, ops_a, ops_b):
    """Write both columns in visual (line-by-line) order, as frame exporters do."""
    merged = sorted(ops_a + ops_b, key=lambda o: (round(o[0], 1), o[1]))
    for y, x, text, kind, size in merged:
        put(page, x, y, text, kind, size)


def draw_running_head(page, pageno: int):
    put(page, MARGIN_L, 40, "Journal of Reproducible Parsing 12 (2026) 1\u20139", "r", 7.5, (0.35, 0.35, 0.35))
    put(page, MARGIN_L, 40, str(pageno), "r", 7.5, (0.35, 0.35, 0.35), align="right", width=MARGIN_R - MARGIN_L)
    put(page, MARGIN_L, 772, "https://example.org/jrp - Preprint under review", "r", 7.5, (0.35, 0.35, 0.35))


TITLE = "Reading-Order Stress Test for Two-Column Scientific PDFs"
AUTHORS = "Ada E. Parser, Boris G. Column, Chen Hu"
AFFIL = "Institute of Document Engineering, Example University, Shanghai 200000, China"
ABSTRACT = (
    "Extracting text from two-column scientific PDFs is error-prone because the content stream "
    "rarely follows the visual order. We present a controlled stress document that combines running "
    "heads, a two-column body, displayed equations, multi-level table headers and cross-page "
    "continuation. The document is generated programmatically, so every word and every cell has an "
    "exact reference sequence. We use it to measure column splicing, dropped lines and table "
    "structure loss in extraction pipelines."
)
INDEX_TERMS = "Document layout analysis, reading order, table structure, PDF text extraction."

P1_LEFT = [
    ("1. Introduction", "heading"),
    ("Scientific articles are routinely typeset in two columns, yet the order in which glyphs are "
     "stored inside the file often differs from the order in which a reader consumes them. A parser "
     "that concatenates text objects in storage order therefore interleaves the left and right "
     "columns and produces sentences that no author wrote. The damage is silent: the output remains "
     "fluent at the line level while the argument becomes incoherent.", "body"),
    ("Prior work addresses the problem with learned layout models or with geometric heuristics. "
     "Learned models generalise well but are expensive to run and hard to audit. Geometric "
     "heuristics are transparent but fragile when columns touch the gutter, when a wide table "
     "interrupts the flow, or when a paragraph continues on the following page.", "body"),
    ("This document isolates those conditions. Section 2 describes the generator and the reading "
     "order model. Section 3 reports the measured behaviour of a baseline extractor and of a "
     "layout-aware parser. Section 4 concludes.", "body"),
]
P1_RIGHT = [
    ("A second source of error is structural. Headings, captions and footnotes are typographically "
     "distinct but semantically bound to the text around them, and a parser that emits a flat string "
     "loses the binding. Table headers that span two rows are especially vulnerable: the merged cell "
     "disappears and the remaining labels lose their meaning.", "body"),
    ("We therefore score four properties separately: character fidelity, reading order, table "
     "structure and evidence traceability. Each property is measured against the generator's own "
     "record rather than against a human annotation, which removes annotator variance from the "
     "comparison.", "body"),
]
P2_LEFT = [
    ("2. Method", "heading"),
    ("2.1 Document generator", "heading2"),
    ("The generator lays out text with an explicit column model: two frames of equal width, a gutter "
     "of twenty points, and a band structure in which full-width elements interrupt the columns. "
     "Text is written line by line across the frames so that the storage order alternates between "
     "columns, which is the failure mode we wish to expose.", "body"),
    ("Ground truth is recorded at generation time. For every paragraph we store the exact string, its "
     "section and its intended ordinal position; for every table we store the logical grid, "
     "including which cells span rows or columns.", "body"),
    ("2.2 Reading-order model", "heading2"),
    ("The parser reconstructs order with a banded XY-cut. Full-width blocks cut the page into "
     "horizontal bands; inside a band, blocks are assigned to columns by the position of the gutter "
     "and read top to bottom, left to right. Running heads are removed before ordering because they "
     "repeat on every page and would otherwise open each page's flow.", "body"),
]
P2_RIGHT = [
    ("Table structure is rebuilt from cell rectangles. Column and row boundaries are clustered from "
     "the rectangles themselves, so a cell that spans two header columns keeps its span instead of "
     "being split into an empty neighbour.", "body"),
    ("Formulae are treated as structural elements. Superscripts and subscripts are recovered from the "
     "baseline shift and font size of each span, and a right-aligned equation number is detached from "
     "the expression so that the two can be cited separately.", "body"),
]

TABLE1 = {
    "caption": "Table 1: Benchmark statistics and results for the three evaluation sets.",
    "grid": [
        ["Dataset", "Size", "", "Result", ""],
        ["", "train", "test", "F1", "EM"],
        ["Layout-A", "1,204", "301", "0.912", "0.874"],
        ["Layout-B", "2,318", "512", "0.897", "0.861"],
        ["Layout-C", "884", "220", "0.934", "0.902"],
    ],
    "spans": [
        {"r": 0, "c": 0, "rowspan": 2, "colspan": 1},
        {"r": 0, "c": 1, "rowspan": 1, "colspan": 2},
        {"r": 0, "c": 3, "rowspan": 1, "colspan": 2},
    ],
}

P2_AFTER = (
    "The results in Table 1 are reproduced by the reference script. Differences below one point are "
    "within the tolerance of the generator's rounding, and the third dataset is deliberately smaller "
    "so that variance dominates."
)

T2_HEADER = ["Variant", "Order", "Table", "Score"]
T2_ROWS = [
    ["baseline", "stream", "none", "0.41"],
    ["+columns", "xy-cut", "none", "0.78"],
    ["+tables", "xy-cut", "grid", "0.89"],
    ["+anchors", "xy-cut", "grid", "0.93"],
]
T2_CAPTION = "Table 2: Ablation of the reading-order model across two pages."


def build(outdir: Path) -> dict:
    doc = pymupdf.open()
    gt = {
        "case_id": "stress-2col",
        "source": "synthetic",
        "paragraphs": [],
        "headings": [],
        "tables": [],
        "references": [],
        "running_heads": ["Journal of Reproducible Parsing 12 (2026) 1\u20139"],
        "footnotes": [],
        "equations": [],
    }

    # ---------------- page 1 ----------------
    p1 = doc.new_page(width=W, height=H)
    draw_running_head(p1, 1)
    put(p1, MARGIN_L, 92, TITLE, "b", 19.5, align="center", width=MARGIN_R - MARGIN_L)
    put(p1, MARGIN_L, 118, AUTHORS, "r", 11, align="center", width=MARGIN_R - MARGIN_L)
    put(p1, MARGIN_L, 134, AFFIL, "i", 8.5, align="center", width=MARGIN_R - MARGIN_L)

    y = 158
    put(p1, MARGIN_L, y, "Abstract\u2014", "b", 9.2)
    x_abs = MARGIN_L + width_of("Abstract\u2014", "b", 9.2) + 3
    first_line = True
    for line in wrap(ABSTRACT, "r", 9.2, MARGIN_R - MARGIN_L - (x_abs - MARGIN_L)):
        put(p1, x_abs if first_line else MARGIN_L, y, line, "r", 9.2)
        first_line = False
        y += 11.2
    y += 4
    put(p1, MARGIN_L, y, "Index Terms\u2014", "b", 9.2)
    x_idx = MARGIN_L + width_of("Index Terms\u2014", "b", 9.2) + 3
    idx_lines = wrap(INDEX_TERMS, "r", 9.2, MARGIN_R - x_idx)
    for i, line in enumerate(idx_lines):
        put(p1, x_idx if i == 0 else MARGIN_L, y, line, "r", 9.2)
        y += 11.2
    gt["paragraphs"].append({"id": "Abstract", "section": "Abstract", "text": ABSTRACT, "role": "abstract"})
    gt["headings"].append({"level": 1, "text": "Abstract", "page": 1})

    body_y = y + 20
    left_ops, left_end = build_ops(P1_LEFT, COL_X[0], body_y)
    right_ops, right_end = build_ops(P1_RIGHT, COL_X[1], body_y)
    draw_interleaved(p1, left_ops, right_ops)

    eq_y = max(left_end, right_end) + 34
    page_left = COL_X[1] + 46
    put(p1, page_left, eq_y, "E = \u03b1x", "i", 10.5)
    x2 = page_left + width_of("E = \u03b1x", "i", 10.5)
    put(p1, x2, eq_y - 3.4, "2", "r", 10.5 * 0.65)
    x3 = x2 + width_of("2", "r", 10.5 * 0.65)
    put(p1, x3, eq_y, " + \u03b2", "i", 10.5)
    x4 = x3 + width_of(" + \u03b2", "i", 10.5)
    put(p1, x4, eq_y + 2.6, "i", "r", 10.5 * 0.65)
    put(p1, COL_X[1], eq_y, "(1)", "r", 9.5, align="right", width=COL_W)
    gt["equations"].append({"number": "1", "text": "E = \u03b1x^{2} + \u03b2_{i}", "page": 1})

    put(p1, COL_X[0], 690, "* Corresponding author. E-mail: ada@example.edu.", "r", 7.8)
    put(p1, COL_X[0], 700, "This work was supported by grant No. 2026-0042.", "r", 7.8)
    gt["footnotes"].append("* Corresponding author. E-mail: ada@example.edu.")

    # ground truth in reading order: left column block, then right column block
    for txt, role in P1_LEFT:
        if role == "body":
            gt["paragraphs"].append({"id": f"P{len(gt['paragraphs'])}", "section": "1. Introduction", "text": txt, "role": "body"})
    for txt, role in P1_RIGHT:
        gt["paragraphs"].append({"id": f"P{len(gt['paragraphs'])}", "section": "1. Introduction", "text": txt, "role": "body"})
    gt["headings"].append({"level": 1, "text": "1. Introduction", "page": 1})

    # ---------------- page 2 ----------------
    p2 = doc.new_page(width=W, height=H)
    draw_running_head(p2, 2)
    left_ops, left_end = build_ops(P2_LEFT, COL_X[0], 72)
    right_ops, right_end = build_ops(P2_RIGHT, COL_X[1], 72)
    draw_interleaved(p2, left_ops, right_ops)
    for txt, role in P2_LEFT:
        if role == "body":
            gt["paragraphs"].append({"id": f"P{len(gt['paragraphs'])}", "section": "2. Method", "text": txt, "role": "body"})
    for txt, role in P2_RIGHT:
        gt["paragraphs"].append({"id": f"P{len(gt['paragraphs'])}", "section": "2. Method", "text": txt, "role": "body"})
    gt["headings"].append({"level": 1, "text": "2. Method", "page": 2})
    gt["headings"].append({"level": 2, "text": "2.1 Document generator", "page": 2})
    gt["headings"].append({"level": 2, "text": "2.2 Reading-order model", "page": 2})

    ty = max(left_end, right_end) + 30
    put(p2, MARGIN_L, ty, TABLE1["caption"], "b", 8.8)
    gt["paragraphs"].append({"id": "TC1", "section": "2. Method", "text": TABLE1["caption"], "role": "caption"})
    top = ty + 8
    col_x = [MARGIN_L, MARGIN_L + 130, MARGIN_L + 230, MARGIN_L + 330, MARGIN_L + 400, MARGIN_R]
    row_h = 16
    n_rows = len(TABLE1["grid"])
    for k in range(n_rows + 1):
        if k == 1:
            p2.draw_line((col_x[1], top + k * row_h), (MARGIN_R, top + k * row_h), width=0.6)
        else:
            p2.draw_line((MARGIN_L, top + k * row_h), (MARGIN_R, top + k * row_h), width=0.6)
    # vertical rules respect the merged header
    p2.draw_line((col_x[0], top), (col_x[0], top + n_rows * row_h), width=0.6)
    p2.draw_line((col_x[1], top), (col_x[1], top + n_rows * row_h), width=0.6)
    p2.draw_line((col_x[2], top + row_h), (col_x[2], top + n_rows * row_h), width=0.6)
    p2.draw_line((col_x[3], top), (col_x[3], top + n_rows * row_h), width=0.6)
    p2.draw_line((col_x[4], top + row_h), (col_x[4], top + n_rows * row_h), width=0.6)
    p2.draw_line((col_x[5], top), (col_x[5], top + n_rows * row_h), width=0.6)

    put(p2, col_x[0] + 3, top + 12, "Dataset", "b", 8.5)
    put(p2, col_x[1], top + 12, "Size", "b", 8.5, align="center", width=col_x[3] - col_x[1])
    put(p2, col_x[3], top + 12, "Result", "b", 8.5, align="center", width=col_x[5] - col_x[3])
    for i, label in enumerate(["", "train", "test", "F1", "EM"]):
        if label:
            put(p2, col_x[i], top + row_h + 12, label, "b", 8.5, align="center", width=col_x[i + 1] - col_x[i])
    for r, row in enumerate(TABLE1["grid"][2:], start=2):
        for c, val in enumerate(row):
            put(p2, col_x[c] + 3, top + r * row_h + 11, val, "r", 8.5)
    gt["tables"].append({
        "id": "T1",
        "caption": TABLE1["caption"],
        "page": 2,
        "n_rows": n_rows,
        "n_cols": 5,
        "spans": TABLE1["spans"],
        "grid": TABLE1["grid"],
    })

    yy = top + n_rows * row_h + 18
    yy, _ = draw_paragraph(p2, MARGIN_L, yy, P2_AFTER, size=9.5, max_w=MARGIN_R - MARGIN_L)
    gt["paragraphs"].append({"id": f"P{len(gt['paragraphs'])}", "section": "2. Method", "text": P2_AFTER, "role": "body"})

    # table 2 starts at the foot of page 2 and continues on page 3
    ty2 = 688
    put(p2, COL_X[0], ty2, T2_CAPTION, "b", 8.6)
    gt["paragraphs"].append({"id": "TC2", "section": "2. Method", "text": T2_CAPTION, "role": "caption"})
    t2top = ty2 + 7
    cxs = [COL_X[0], COL_X[0] + 60, COL_X[0] + 120, COL_X[0] + 175, COL_X[0] + 225]
    for k in range(3):
        p2.draw_line((cxs[0], t2top + k * 14), (cxs[-1], t2top + k * 14), width=0.6)
    for x in cxs:
        p2.draw_line((x, t2top), (x, t2top + 2 * 14), width=0.6)
    for i, h in enumerate(T2_HEADER):
        put(p2, cxs[i] + 2, t2top + 10, h, "b", 8)
    for c, val in enumerate(T2_ROWS[0]):
        put(p2, cxs[c] + 2, t2top + 24, val, "r", 8)
    gt["tables"].append({
        "id": "T2a", "caption": T2_CAPTION, "page": 2, "n_rows": 2, "n_cols": 4,
        "spans": [], "grid": [T2_HEADER, T2_ROWS[0]], "continued": True,
    })

    # ---------------- page 3 ----------------
    p3 = doc.new_page(width=W, height=H)
    draw_running_head(p3, 3)
    t3top = 72
    for k in range(5):
        p3.draw_line((cxs[0], t3top + k * 14), (cxs[-1], t3top + k * 14), width=0.6)
    for x in cxs:
        p3.draw_line((x, t3top), (x, t3top + 4 * 14), width=0.6)
    for i, h in enumerate(T2_HEADER):
        put(p3, cxs[i] + 2, t3top + 10, h, "b", 8)
    for r, row in enumerate(T2_ROWS[1:], start=1):
        for c, val in enumerate(row):
            put(p3, cxs[c] + 2, t3top + 10 + r * 14, val, "r", 8)
    gt["tables"].append({
        "id": "T2b", "caption": "", "page": 3, "n_rows": 3, "n_cols": 4,
        "spans": [], "grid": [T2_HEADER] + T2_ROWS[1:], "continued": True,
    })

    y3 = t3top + 3 * 14 + 24
    put(p3, COL_X[0], y3, "3. Results", "b", 11)
    gt["headings"].append({"level": 1, "text": "3. Results", "page": 3})
    y3 += 16
    res_text = ("Reading order is recovered without column splicing on all three pages. The full-width "
                "table interrupts the columns correctly, and the two-row header keeps its spans. The "
                "continuation on page 3 is linked to the table that started on page 2.")
    y3, _ = draw_paragraph(p3, COL_X[0], y3, res_text, size=9.5, max_w=COL_W)
    gt["paragraphs"].append({"id": f"P{len(gt['paragraphs'])}", "section": "3. Results", "text": res_text, "role": "body"})

    y3 += 12
    put(p3, COL_X[0], y3, "4. Conclusion", "b", 11)
    gt["headings"].append({"level": 1, "text": "4. Conclusion", "page": 3})
    y3 += 16
    con = ("A transparent geometric model, scored against a generator, exposes exactly the failures "
           "that matter for literature parsing: spliced columns, absorbed tables and lost spans.")
    y3, _ = draw_paragraph(p3, COL_X[0], y3, con, size=9.5, max_w=COL_W)
    gt["paragraphs"].append({"id": f"P{len(gt['paragraphs'])}", "section": "4. Conclusion", "text": con, "role": "body"})

    y3 += 22
    put(p3, COL_X[0], y3, "References", "b", 11)
    gt["headings"].append({"level": 1, "text": "References", "page": 3})
    y3 += 14
    refs = [
        "[1] A. Parser and B. Column, \u201cLayout-aware extraction of two-column articles,\u201d J. Doc. Eng., vol. 12, no. 3, pp. 1\u20139, 2024.",
        "[2] C. Hu, \u201cTable structure recovery from cell rectangles,\u201d in Proc. ICDAR, 2025, pp. 44\u201352.",
        "[3] D. Anchor, \u201cEvidence traceability for machine reading,\u201d arXiv:2601.01234, 2026.",
        "[4] E. Gutter, \u201cReading order without learning,\u201d ACM TOIMS, vol. 8, pp. 101\u2013118, 2023.",
    ]
    for r in refs:
        y3, _ = draw_paragraph(p3, COL_X[0], y3, r, size=8.2, max_w=COL_W, leading=10.2)
        y3 += 3
    gt["references"] = refs

    outdir.mkdir(parents=True, exist_ok=True)
    doc.set_metadata({"title": TITLE, "author": AUTHORS, "producer": "stress-generator"})
    doc.save(str(outdir / "stress-2col.pdf"), garbage=4, deflate=True)
    doc.close()
    (outdir / "ground_truth.json").write_text(json.dumps(gt, ensure_ascii=False, indent=2), encoding="utf-8")
    return gt


if __name__ == "__main__":
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(".")
    g = build(target)
    print(f"written {target / 'stress-2col.pdf'} paragraphs={len(g['paragraphs'])} tables={len(g['tables'])}")
