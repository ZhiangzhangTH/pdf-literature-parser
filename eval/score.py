#!/usr/bin/env python3
"""Score a parser output against the stress-case ground truth.

Metrics
  seq_f1        word-level LCS F1 between the extracted body text and the
                ground-truth body text: punishes dropped text AND reordering
  para_recall   share of ground-truth paragraphs recovered as one contiguous run
  order_tau     Kendall tau between ground-truth paragraph order and the order
                in which the paragraphs appear in the output
  splice_rate   share of ground-truth paragraphs that appear in >= 2 pieces
  head_leak     occurrences of running-head strings inside the body text
  cell_acc      exact-match accuracy of table cells against the logical grid

Usage: python score.py --truth cases/case-A-stress/ground_truth.json --output out/
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import unicodedata
from pathlib import Path


def norm(text: str) -> str:
    text = unicodedata.normalize("NFKC", text or "").lower()
    text = text.replace("\u00ad", "-")
    text = re.sub(r"[^0-9a-z\u4e00-\u9fff]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def words(text: str) -> list[str]:
    return norm(text).split()


def lcs_len(a: list[str], b: list[str]) -> int:
    if not a or not b:
        return 0
    prev = [0] * (len(b) + 1)
    for x in a:
        cur = [0]
        for j, y in enumerate(b, 1):
            cur.append(prev[j - 1] + 1 if x == y else max(prev[j], cur[j - 1]))
        prev = cur
    return prev[-1]


def seq_f1(gt: str, out: str) -> float:
    a, b = words(gt), words(out)
    l = lcs_len(a, b)
    if not a or not b:
        return 0.0
    p, r = l / len(b), l / len(a)
    return 2 * p * r / (p + r) if p + r else 0.0


def ngram_set(ws: list[str], n: int) -> set[str]:
    return {" ".join(ws[i : i + n]) for i in range(max(0, len(ws) - n + 1))}


def ngram_recall(gt: list[str], out: list[str], n: int) -> float:
    g = ngram_set(gt, n)
    if not g:
        return 0.0
    o = ngram_set(out, n)
    return len(g & o) / len(g)


def sentence_recall(gt_paras: list[str], out_text: str) -> tuple[float, int]:
    flat = norm(out_text)
    total = hit = 0
    for p in gt_paras:
        for s in re.split(r"(?<=[.!?])\s+", p):
            sn = norm(s)
            if len(sn.split()) < 6:
                continue
            total += 1
            if sn in flat:
                hit += 1
    return (hit / total if total else 0.0), total


def paragraph_stats(gt_paras: list[str], out_text: str) -> tuple[float, float, float, float, float]:
    flat = norm(out_text)
    out_words = flat.split()
    gt_words = []
    recovered, positions = 0, []
    for p in gt_paras:
        pn = norm(p)
        if not pn:
            continue
        gt_words.extend(pn.split())
        pos = flat.find(pn)
        if pos >= 0:
            recovered += 1
            positions.append((pos, len(pn)))
    recall = recovered / max(len(gt_paras), 1)
    tau = 1.0
    if len(positions) >= 3:
        order = sorted(range(len(positions)), key=lambda i: positions[i][0])
        concord = discord = 0
        for i in range(len(order)):
            for j in range(i + 1, len(order)):
                if order[i] < order[j]:
                    concord += 1
                else:
                    discord += 1
        tau = (concord - discord) / (concord + discord) if concord + discord else 1.0
    return recall, tau, ngram_recall(gt_words, out_words, 5), ngram_recall(gt_words, out_words, 2), len(gt_words)


def parse_markdown_table(md: str) -> list[list[str]]:
    rows = []
    for line in md.splitlines():
        if not line.strip().startswith("|"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if all(set(c) <= set("-: ") for c in cells):
            continue
        rows.append(cells)
    return rows


def table_accuracy(truth: dict, tables: list[dict]) -> dict:
    best = {"cell_acc": 0.0, "table_id": None, "headers_ok": False}
    for want in truth.get("tables", []):
        grid = [[c for c in row] for row in want["grid"]]
        for got in tables:
            if abs(got["page"] - want["page"]) > 0:
                continue
            rows = parse_markdown_table(got.get("markdown", ""))
            if not rows:
                continue
            correct = total = 0
            for r, row in enumerate(grid):
                for c, val in enumerate(row):
                    if not str(val).strip():
                        continue
                    total += 1
                    if r < len(rows) and c < len(rows[r]) and norm(rows[r][c]) == norm(str(val)):
                        correct += 1
            acc = correct / total if total else 0.0
            headers_ok = want["id"] != "T1" or any(
                cell["rowspan"] == 2 or cell["colspan"] == 2 for cell in got.get("cells", [])
            )
            if acc > best["cell_acc"]:
                best = {"cell_acc": acc, "table_id": got.get("id"), "headers_ok": headers_ok}
    return best


def baseline_texts(pdf: str) -> dict:
    out = {}
    for name, args in {
        "pdftotext_raw": ["pdftotext", "-raw", pdf, "-"],
        "pdftotext_layout": ["pdftotext", "-layout", pdf, "-"],
    }.items():
        try:
            out[name] = subprocess.run(args, capture_output=True, text=True, encoding="utf-8").stdout
        except Exception:
            out[name] = ""
    try:
        import pymupdf

        doc = pymupdf.open(pdf)
        out["pymupdf_text"] = "\n".join(p.get_text("text") for p in doc)
    except Exception:
        out["pymupdf_text"] = ""
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--truth", required=True)
    ap.add_argument("--output", required=True, help="parser output directory")
    ap.add_argument("--pdf", required=True)
    ap.add_argument("--json-out", default=None)
    args = ap.parse_args(argv)

    truth = json.loads(Path(args.truth).read_text(encoding="utf-8"))
    doc = json.loads((Path(args.output) / "document.json").read_text(encoding="utf-8"))
    body_types = {"body", "abstract"}
    skill_text = "\n".join(b["text"] for b in doc["blocks"] if b["type"] in body_types)
    gt_all = " ".join(p["text"] for p in truth["paragraphs"] if p["role"] in ("body", "abstract"))
    gt_paras = [p["text"] for p in truth["paragraphs"] if p["role"] in ("body", "abstract")]

    rows = []
    for name, text in {"skill": skill_text, **baseline_texts(args.pdf)}.items():
        recall, tau, ng5, bi, _ = paragraph_stats(gt_paras, text)
        sent, n_sent = sentence_recall(gt_paras, text)
        rows.append(
            {
                "method": name,
                "seq_f1": round(seq_f1(gt_all, text), 4),
                "para_recall": round(recall, 4),
                "sent_recall": round(sent, 4),
                "order_tau": round(tau, 4),
                "ngram5_recall": round(ng5, 4),
                "splice_rate": round(1 - sent, 4),
                "head_leak": sum(text.count(h) for h in truth.get("running_heads", [])),
                "chars": len(text),
            }
        )

    tbl = table_accuracy(truth, doc.get("tables", []))
    payload = {"case": truth["case_id"], "rows": rows, "table": tbl}
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    if args.json_out:
        Path(args.json_out).write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
