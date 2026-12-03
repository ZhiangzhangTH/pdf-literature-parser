#!/usr/bin/env python3
"""Negative-first regression suite for literature-translator.

Builds its own inputs at run time (no binary fixtures).  Checks the behaviours
that matter when the material or translation is hostile: no invented segments,
no silent missing segments, no dropped numbers, honest status.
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
    "Abstract We study the attention mechanism in transformer models and report a BLEU of 34.5.",
    "1 Introduction Neural machine translation systems use learning rate 1e-3 and batch size 32.",
    "2 Method The attention module is defined in Eq. (3). The model has 12 layers.",
    "3 Experiments On the WMT14 dataset the system reaches 28.4 BLEU as shown in Fig. 2.",
    "4 Conclusion The method improves translation quality compared with the baseline [12, 14].",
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
    (inp / "case.json").write_text(json.dumps({"case_id": name, "task": "translate to Chinese",
        "output_contract": {"terminology_table": "list", "bilingual_paragraphs": "list",
                            "translation_notes": "list", "untranslated_or_uncertain": "list",
                            "task_specific_value": "string"}}), encoding="utf-8")
    out = tmp / (name + "_out")
    return inp, out


def case_extract(tmp: Path) -> list:
    inp, out = setup(tmp, "extract")
    r = run(inp, out)
    return [
        ("extract: partial status", r.get("status") == "partial", f"status={r.get('status')}"),
        ("extract: segments found", len(r.get("bilingual_paragraphs", [])) >= 3, f"segs={len(r.get('bilingual_paragraphs', []))}"),
        ("extract: glossary non-empty", len(r.get("terminology_table", [])) >= 1, f"gloss={len(r.get('terminology_table', []))}"),
        ("extract: contract fields present", all(k in r for k in ("terminology_table", "bilingual_paragraphs", "translation_notes", "untranslated_or_uncertain", "task_specific_value")), ""),
    ]


def case_full(tmp: Path) -> list:
    inp, out = setup(tmp, "full")
    run(inp, out)
    work = out.parent / "work"
    segs = json.loads((work / "segments.json").read_text(encoding="utf-8"))
    tgt = [{"seg_id": s["seg_id"], "tgt": "译文 " + s["src"]} for s in segs]
    (work / "translation.json").write_text(json.dumps({"segments": tgt}, ensure_ascii=False), encoding="utf-8")
    r = run(inp, out, finalize=True)
    return [
        ("full: success status", r.get("status") == "success", f"status={r.get('status')}"),
        ("full: all segments translated", len(r.get("bilingual_paragraphs", [])) == len(segs), ""),
    ]


def case_missing(tmp: Path) -> list:
    inp, out = setup(tmp, "missing")
    run(inp, out)
    work = out.parent / "work"
    segs = json.loads((work / "segments.json").read_text(encoding="utf-8"))
    tgt = [{"seg_id": s["seg_id"], "tgt": "译文 " + s["src"]} for s in segs[:-1]]  # drop last
    (work / "translation.json").write_text(json.dumps({"segments": tgt}, ensure_ascii=False), encoding="utf-8")
    r = run(inp, out, finalize=True)
    blob = json.dumps(r.get("uncertainties", []), ensure_ascii=False)
    return [
        ("missing: partial status", r.get("status") == "partial", f"status={r.get('status')}"),
        ("missing: gap reported", "missing" in blob, blob[:60]),
    ]


def case_number_drop(tmp: Path) -> list:
    inp, out = setup(tmp, "numdrop")
    run(inp, out)
    work = out.parent / "work"
    segs = json.loads((work / "segments.json").read_text(encoding="utf-8"))
    tgt = []
    for s in segs:
        t = s["src"].replace("28.4", "28")  # corrupt a number
        tgt.append({"seg_id": s["seg_id"], "tgt": "译文 " + t})
    (work / "translation.json").write_text(json.dumps({"segments": tgt}, ensure_ascii=False), encoding="utf-8")
    r = run(inp, out, finalize=True)
    blob = json.dumps(r.get("uncertainties", []), ensure_ascii=False)
    return [
        ("number drop: not reported success", r.get("status") != "success", f"status={r.get('status')}"),
        ("number drop: flagged", "not preserved" in blob, blob[:80]),
    ]


def case_text(tmp: Path) -> list:
    inp = tmp / "text_in"
    inp.mkdir(parents=True)
    (inp / "source.txt").write_text("\n\n".join(PARAS), encoding="utf-8")
    (inp / "case.json").write_text(json.dumps({"case_id": "text", "task": "translate"}), encoding="utf-8")
    out = tmp / "text_out"
    r = run(inp, out)
    return [
        ("text material: segments found", len(r.get("bilingual_paragraphs", [])) >= 3, f"segs={len(r.get('bilingual_paragraphs', []))}"),
        ("text material: partial status", r.get("status") == "partial", ""),
    ]


def case_empty(tmp: Path) -> list:
    inp = tmp / "empty_in"
    inp.mkdir(parents=True)
    (inp / "case.json").write_text(json.dumps({"case_id": "empty"}), encoding="utf-8")
    out = tmp / "empty_out"
    r = run(inp, out)
    return [
        ("empty: failed status", r.get("status") == "failed", f"status={r.get('status')}"),
        ("empty: reason recorded", bool(r.get("uncertainties")), ""),
    ]


def make_twocol(path: Path) -> None:
    import pymupdf as fitz
    doc = fitz.open()
    page = doc.new_page(width=612, height=792)
    left = "\n\n".join([
        "1 Introduction Left column paragraph one with enough text to read.",
        "2 Method Left column paragraph two continues the discussion.",
        "3 Experiments Left column paragraph three ends the left column."])
    right = "\n\n".join([
        "4 Results Right column paragraph one starts the right column.",
        "5 Discussion Right column paragraph two continues.",
        "6 Conclusion Right column paragraph three finishes."])
    page.insert_textbox(fitz.Rect(40, 60, 300, 750), left, fontsize=10)
    page.insert_textbox(fitz.Rect(320, 60, 580, 750), right, fontsize=10)
    doc.save(str(path))
    doc.close()


def case_twocol(tmp: Path) -> list:
    inp = tmp / "twocol_in"
    inp.mkdir(parents=True)
    make_twocol(inp / "paper.pdf")
    (inp / "case.json").write_text(json.dumps({"case_id": "twocol", "task": "translate"}), encoding="utf-8")
    out = tmp / "twocol_out"
    r = run(inp, out)
    srcs = " | ".join(s.get("source_text", "") for s in r.get("bilingual_paragraphs", []))
    l1 = srcs.find("Left column paragraph one")
    l3 = srcs.find("Left column paragraph three")
    r1 = srcs.find("Right column paragraph one")
    return [
        ("twocol: segments found", len(r.get("bilingual_paragraphs", [])) >= 3, f"segs={len(r.get('bilingual_paragraphs', []))}"),
        ("twocol: left precedes right", -1 < l1 < r1, f"l1={l1} r1={r1}"),
        ("twocol: no interleaving (left column complete first)", -1 < l3 < r1, f"l3={l3} r1={r1}"),
    ]


CASES = {
    "extract": case_extract, "full": case_full, "missing": case_missing,
    "numdrop": case_number_drop, "text": case_text, "empty": case_empty,
    "twocol": case_twocol,
}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", choices=sorted(CASES), default=None)
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args(argv)
    names = [args.case] if args.case else list(CASES)
    tmp = Path(tempfile.mkdtemp(prefix="littr-tests-"))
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
