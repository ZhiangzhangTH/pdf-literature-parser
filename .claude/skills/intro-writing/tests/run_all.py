#!/usr/bin/env python3
"""Regression for intro-writing: template, finalize, empty-input honesty."""
from __future__ import annotations
import argparse, json, shutil, subprocess, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MAIN = ROOT / "scripts" / "main.py"
sys.dont_write_bytecode = True

NOTES = "Prior work [1] studied GNN for graphs but left long-range dependencies open.\n" \
        "Reference [1]: A. Author, 2024, Graph Neural Networks.\n"


def run(inp: Path, out: Path, finalize=False):
    cmd = [sys.executable, str(MAIN), "--input", str(inp), "--output", str(out), "--work", str(out.parent / "work")]
    if finalize:
        cmd.append("--finalize")
    subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    r = out / "result.json"
    return json.loads(r.read_text(encoding="utf-8")) if r.exists() else {}


def setup(tmp, name, with_material=True):
    inp = tmp / f"{name}_in"
    inp.mkdir(parents=True)
    if with_material:
        (inp / "notes.md").write_text(NOTES, encoding="utf-8")
        (inp / "refs.json").write_text(json.dumps({"1": {"author": "A. Author", "year": 2024}}), encoding="utf-8")
    (inp / "case.json").write_text(json.dumps({
        "case_id": name, "task": "write introduction",
        "output_contract": {k: "required" for k in
                            ["background", "related_work", "research_gap", "contributions", "citation_anchors"]}}),
        encoding="utf-8")
    return inp, tmp / f"{name}_out"


def case_extract(tmp):
    inp, out = setup(tmp, "extract")
    r = run(inp, out)
    return [
        ("extract: partial", r.get("status") == "partial", ""),
        ("extract: sources found", len(r.get("sources", [])) >= 1, ""),
        ("extract: contract fields present", all(k in r for k in ("background", "related_work", "research_gap", "contributions", "citation_anchors")), ""),
    ]


def case_full(tmp):
    inp, out = setup(tmp, "full")
    run(inp, out)
    work = out.parent / "work"
    draft = {"_material": json.loads((work / "material.json").read_text(encoding="utf-8")),
             "background": {"text": "Graph neural networks [1] matter."},
             "related_work": {"text": "Prior work [1] studied graphs."},
             "research_gap": {"text": "long-range dependencies", "gap": ["long-range"]},
             "contributions": ["handle long-range dependencies"],
             "citation_anchors": [{"source_id": "notes", "quote": "long-range", "claim": "gap"}]}
    (work / "draft.json").write_text(json.dumps(draft, ensure_ascii=False), encoding="utf-8")
    r = run(inp, out, finalize=True)
    return [
        ("full: success", r.get("status") == "success", f"status={r.get('status')}"),
        ("full: contributions present", len(r.get("contributions", [])) == 1, ""),
    ]


def case_empty(tmp):
    inp, out = setup(tmp, "empty", with_material=False)
    r = run(inp, out)
    return [
        ("empty: not success", r.get("status") != "success", ""),
        ("empty: reason recorded", bool(r.get("uncertainty")), ""),
    ]


CASES = {"extract": case_extract, "full": case_full, "empty": case_empty}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", choices=sorted(CASES), default=None)
    a = ap.parse_args()
    names = [a.case] if a.case else list(CASES)
    tmp = Path(tempfile.mkdtemp(prefix="intro-tests-"))
    tot = passed = 0
    try:
        for n in names:
            for label, ok, detail in CASES[n](tmp):
                tot += 1
                passed += bool(ok)
                if not ok:
                    print(f"[FAIL] {label} ({detail})")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print(f"{passed}/{tot} checks passed")
    return 0 if passed == tot else 1


if __name__ == "__main__":
    raise SystemExit(main())
