#!/usr/bin/env python3
"""Negative-first regression suite for nanopublication.

Builds its own inputs at run time.  Checks the behaviours that matter under
hostile material: no invented segments, evidence must match the source, relation
must stay inside the controlled vocabulary, missing material fails honestly.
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
    "Abstract We study speech recognition with non-linguistic supervision and report results.",
    "1 Introduction The proposed model reaches 28.4 BLEU on the WMT14 test set.",
    "2 Method The encoder uses 12 transformer layers and a learning rate of 1e-3.",
    "3 Results The system improves 2.1 BLEU over the baseline as shown in Fig. 2.",
    "4 Conclusion The method extends prior work [12] and indicates the representation matters.",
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
    (inp / "case.json").write_text(json.dumps({"case_id": name, "task": "nanopublication",
        "output_contract": {"assertions": "list", "triples": "list", "sources": "list"}}), encoding="utf-8")
    return inp, tmp / (name + "_out")


def _fill(work: Path, segs: list, mutate=None) -> None:
    def mk(i, seg):
        return {
            "id": f"a{i:03d}", "claim": f"claim {i} from segment", "subject": "model",
            "relation": "achieves", "object": "28.4 BLEU",
            "evidence": {"quote": seg["src"][:40], "seg_id": seg["seg_id"],
                         "page": seg.get("page"), "para": seg.get("para")},
            "provenance": {"source": "https://doi.org/10.0000/example"},
            "confidence": "high", "basis": "direct", "status": "pending",
        }
    assertions = [mk(i + 1, seg) for i, seg in enumerate(segs[:2])]
    if mutate:
        mutate(assertions)
    (work / "assertions.json").write_text(
        json.dumps({"meta": {"paper_title": "Demo"}, "assertions": assertions}, ensure_ascii=False),
        encoding="utf-8")


def case_extract(tmp: Path) -> list:
    inp, out = setup(tmp, "extract")
    r = run(inp, out)
    return [
        ("extract: partial status", r.get("status") == "partial", f"status={r.get('status')}"),
        ("extract: segments found", len(r.get("sources", [])) >= 3, f"srcs={len(r.get('sources', []))}"),
        ("extract: no assertions yet", len(r.get("assertions", [])) == 0, ""),
        ("extract: contract fields present", all(k in r for k in ("assertions", "triples", "sources")), ""),
    ]


def case_full(tmp: Path) -> list:
    inp, out = setup(tmp, "full")
    run(inp, out)
    work = out.parent / "work"
    segs = json.loads((work / "segments.json").read_text(encoding="utf-8"))
    _fill(work, segs)
    r = run(inp, out, finalize=True)
    return [
        ("full: success status", r.get("status") == "success", f"status={r.get('status')}"),
        ("full: verified count", r["counts"]["verified"] == 2, f"v={r['counts']['verified']}"),
        ("full: triples derived", len(r.get("machine_readable_export", {}).get("triples", [])) == 2, ""),
        ("full: trig exported", (out / "nanopubs.trig").exists(), ""),
    ]


def case_bad_relation(tmp: Path) -> list:
    inp, out = setup(tmp, "badrel")
    run(inp, out)
    work = out.parent / "work"
    segs = json.loads((work / "segments.json").read_text(encoding="utf-8"))
    _fill(work, segs, mutate=lambda a: a[0].__setitem__("relation", "frobnicates"))
    r = run(inp, out, finalize=True)
    blob = json.dumps(r.get("uncertainty", []), ensure_ascii=False)
    return [
        ("bad relation: not success", r.get("status") != "success", f"status={r.get('status')}"),
        ("bad relation: flagged", "controlled vocabulary" in blob, blob[:70]),
    ]


def case_unresolved_quote(tmp: Path) -> list:
    inp, out = setup(tmp, "unresolved")
    run(inp, out)
    work = out.parent / "work"
    segs = json.loads((work / "segments.json").read_text(encoding="utf-8"))
    _fill(work, segs, mutate=lambda a: a[1]["evidence"].__setitem__("quote", "not in the source text at all"))
    r = run(inp, out, finalize=True)
    return [
        ("unresolved quote: unresolved counted", r["counts"]["unresolved"] >= 1, ""),
        ("unresolved quote: not full success", r.get("status") != "success", ""),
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


def case_text(tmp: Path) -> list:
    inp = tmp / "text_in"
    inp.mkdir(parents=True)
    (inp / "source.txt").write_text("\n\n".join(PARAS), encoding="utf-8")
    (inp / "case.json").write_text(json.dumps({"case_id": "text", "task": "nanopublication"}), encoding="utf-8")
    out = tmp / "text_out"
    r = run(inp, out)
    return [
        ("text: segments found", len(r.get("sources", [])) >= 3, f"srcs={len(r.get('sources', []))}"),
        ("text: partial status", r.get("status") == "partial", ""),
    ]


CASES = {
    "extract": case_extract, "full": case_full, "badrel": case_bad_relation,
    "unresolved": case_unresolved_quote, "empty": case_empty, "text": case_text,
}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", choices=sorted(CASES), default=None)
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args(argv)
    names = [args.case] if args.case else list(CASES)
    tmp = Path(tempfile.mkdtemp(prefix="nanopub-tests-"))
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
