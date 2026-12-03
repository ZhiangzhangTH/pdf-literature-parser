#!/usr/bin/env python3
"""Negative-first regression suite for knowledge-graph.

Builds its own inputs at run time.  Checks entity/relation anchors, controlled
vocabulary, dangling-relation detection, evidence presence, and honest failure.
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MAIN = ROOT / "scripts" / "main.py"
sys.dont_write_bytecode = True

PARAS = [
    "Abstract We study speech recognition with non-linguistic supervision.",
    "1 Introduction The proposed model uses BERT as the encoder.",
    "2 Method The encoder has 12 transformer layers and a learning rate of 1e-3.",
    "3 Experiments The model achieves 28.4 BLEU on the WMT14 dataset.",
    "4 Conclusion The method extends prior work [12] and validates the hypothesis.",
]


def make_pdf(path: Path) -> None:
    import pymupdf as fitz
    doc = fitz.open()
    page = doc.new_page()
    page.insert_textbox(fitz.Rect(72, 60, 540, 760), "\n\n".join(PARAS), fontsize=11)
    doc.save(str(path))
    doc.close()


def run(inp: Path, out: Path, finalize: bool = False) -> dict:
    cmd = [sys.executable, str(MAIN), "--input", str(inp), "--output", str(out), "--work", str(out.parent / "work")]
    if finalize:
        cmd.append("--finalize")
    subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    res = out / "result.json"
    return json.loads(res.read_text(encoding="utf-8")) if res.exists() else {}


def setup(tmp: Path, name: str, pdf: bool = True) -> tuple[Path, Path]:
    inp = tmp / (name + "_in")
    inp.mkdir(parents=True)
    if pdf:
        make_pdf(inp / "paper.pdf")
    (inp / "case.json").write_text(json.dumps({"case_id": name, "task": "knowledge graph",
        "output_contract": {"entities": "list", "relations": "list", "graph": "object"}}), encoding="utf-8")
    return inp, tmp / (name + "_out")


def _seg(work: Path, idx: int) -> dict:
    return json.loads((work / "segments.json").read_text(encoding="utf-8"))[idx]


def _fill(work: Path, mutate=None) -> None:
    e1 = {"id": "e01", "name": "BERT", "type": "model",
          "evidence": {"quote": "uses BERT as the encoder", "seg_id": "", "page": None, "para": None}}
    e2 = {"id": "e02", "name": "WMT14", "type": "dataset",
          "evidence": {"quote": "achieves 28.4 BLEU on the WMT14 dataset", "seg_id": "", "page": None, "para": None}}
    r1 = {"id": "r01", "head": "e01", "relation": "uses", "tail": "e02",
          "evidence": {"quote": "uses BERT as the encoder", "seg_id": "", "page": None, "para": None}}
    entities, relations = [e1, e2], [r1]
    if mutate:
        mutate(entities, relations)
    (work / "graph.json").write_text(
        json.dumps({"meta": {"paper_title": "Demo"}, "entities": entities, "relations": relations},
                   ensure_ascii=False), encoding="utf-8")


def case_extract(tmp: Path) -> list:
    inp, out = setup(tmp, "extract")
    r = run(inp, out)
    return [
        ("extract: partial status", r.get("status") == "partial", f"status={r.get('status')}"),
        ("extract: segments found", len(r.get("sources", [])) >= 3, f"srcs={len(r.get('sources', []))}"),
        ("extract: no entities yet", len(r.get("entities", [])) == 0, ""),
        ("extract: contract fields present", all(k in r for k in ("entities", "relations", "graph")), ""),
    ]


def case_full(tmp: Path) -> list:
    inp, out = setup(tmp, "full")
    run(inp, out)
    work = out.parent / "work"
    _fill(work)
    r = run(inp, out, finalize=True)
    return [
        ("full: success status", r.get("status") == "success", f"status={r.get('status')}"),
        ("full: counts", r["counts"]["entities"] == 2 and r["counts"]["relations"] == 1, ""),
        ("full: graph exported", (out / "graph.json").exists() and (out / "graph.csv").exists(), ""),
    ]


def case_dangling(tmp: Path) -> list:
    inp, out = setup(tmp, "dangling")
    run(inp, out)
    work = out.parent / "work"
    _fill(work, mutate=lambda e, r: r[0].__setitem__("tail", "e99"))
    r = run(inp, out, finalize=True)
    blob = json.dumps(r.get("uncertainty", []), ensure_ascii=False)
    return [
        ("dangling: not success", r.get("status") != "success", f"status={r.get('status')}"),
        ("dangling: flagged", "not among entity ids" in blob, blob[:60]),
    ]


def case_bad_type(tmp: Path) -> list:
    inp, out = setup(tmp, "badtype")
    run(inp, out)
    work = out.parent / "work"
    _fill(work, mutate=lambda e, r: e[0].__setitem__("type", "widget"))
    r = run(inp, out, finalize=True)
    blob = json.dumps(r.get("uncertainty", []), ensure_ascii=False)
    return [
        ("bad type: flagged", "not in vocabulary" in blob, blob[:60]),
    ]


def case_unresolved_quote(tmp: Path) -> list:
    inp, out = setup(tmp, "unresolved")
    run(inp, out)
    work = out.parent / "work"
    _fill(work, mutate=lambda e, r: e[0]["evidence"].__setitem__("quote", "completely absent text"))
    r = run(inp, out, finalize=True)
    blob = json.dumps(r.get("uncertainty", []), ensure_ascii=False)
    return [
        ("unresolved quote: flagged", "not found in material" in blob, blob[:60]),
    ]


def case_empty(tmp: Path) -> list:
    inp = tmp / "empty_in"
    inp.mkdir(parents=True)
    (inp / "case.json").write_text(json.dumps({"case_id": "empty"}), encoding="utf-8")
    out = tmp / "empty_out"
    r = run(inp, out)
    return [
        ("empty: failed status", r.get("status") == "failed", f"status={r.get('status')}"),
        ("empty: reason recorded", bool(r.get("uncertainty")), ""),
    ]


CASES = {
    "extract": case_extract, "full": case_full, "dangling": case_dangling,
    "badtype": case_bad_type, "unresolved": case_unresolved_quote, "empty": case_empty,
}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", choices=sorted(CASES), default=None)
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args(argv)
    names = [args.case] if args.case else list(CASES)
    tmp = Path(tempfile.mkdtemp(prefix="kg-tests-"))
    total = passed = 0
    failed = []
    try:
        for name in names:
            for label, ok, detail in CASES[name](tmp):
                total += 1
                passed += bool(ok)
                if not ok:
                    failed.append(f"{label} ({detail})")
                if args.verbose or not ok:
                    print(f"[{'PASS' if ok else 'FAIL'}] {label}" + ("" if ok else f"  ({detail})"))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print(f"\n{passed}/{total} checks passed")
    for f in failed:
        print("  FAIL:", f)
    return 0 if passed == total else 1


if __name__ == "__main__":
    raise SystemExit(main())
