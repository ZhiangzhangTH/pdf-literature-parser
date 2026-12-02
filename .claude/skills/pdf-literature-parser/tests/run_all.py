#!/usr/bin/env python3
"""Negative-first regression suite for pdf-literature-parser.

Every case builds its own PDF at run time (no binary fixtures ship with the
skill) and asserts the behaviour that matters when input is hostile: the skill
must never invent text, never leave a contract field silently missing, and never
return nothing at all.

    python tests/run_all.py            # all cases
    python tests/run_all.py --case encrypted -v

Exit code 0 only when every assertion passes.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MAIN = ROOT / "scripts" / "main.py"
sys.dont_write_bytecode = True

BODY = {
    "Abstract": "This paper studies how children acquire speech representations. "
                "We train a model on child-directed speech and compare it with adult-directed speech.",
    "1 Introduction": "Speech directed to children differs from adult-directed speech in prosody and vocabulary. "
                      "Prior work has not separated the two registers.",
    "2 Method": "We use a convolutional encoder trained with a contrastive objective. "
                "The learning rate is 1e-3 and the batch size is 32.",
    "3 Experiments": "We evaluate on the Brent corpus and report accuracy and F1.",
    "4 Conclusion": "Child-directed speech yields stronger representations. "
                    "A limitation is the small corpus size.",
}


def make_pdf(path: Path, pages: int = 3, encrypt: bool = False, blank: bool = False) -> None:
    import pymupdf as fitz
    doc = fitz.open()
    for i in range(pages):
        page = doc.new_page()
        if blank:
            page.draw_rect(fitz.Rect(50, 50, 500, 700), color=None, fill=(0.9, 0.9, 0.9))
            continue
        y = 72
        page.insert_text((72, y), f"Page {i + 1}", fontsize=9)
        y += 24
        for head, body in BODY.items():
            page.insert_text((72, y), head, fontsize=13)
            y += 18
            for chunk in [body[j:j + 90] for j in range(0, len(body), 90)]:
                page.insert_text((72, y), chunk, fontsize=10)
                y += 14
                if y > 720:
                    break
            if y > 720:
                break
    if encrypt:
        doc.save(str(path), encryption=fitz.PDF_ENCRYPT_AES_256, owner_pw="owner", user_pw="secret")
    else:
        doc.save(str(path))
    doc.close()


def run(pdf: Path, out: Path, case: dict | None = None, extra: list[str] | None = None) -> tuple[dict, str]:
    inp = out.parent / (out.name + "_in")
    if inp.exists():
        shutil.rmtree(inp)
    inp.mkdir(parents=True)
    if pdf and pdf.exists():
        shutil.copyfile(pdf, inp / "paper.pdf")
    if case is not None:
        (inp / "case.json").write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")
    cmd = [sys.executable, str(MAIN), "--input", str(inp), "--output", str(out), "--work", str(out.parent / "work")]
    cmd += extra or []
    p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    res_path = out / "result.json"
    res = json.loads(res_path.read_text(encoding="utf-8")) if res_path.exists() else {}
    return res, (p.stdout or "") + (p.stderr or "")


BASE_CASE = {"case_id": "t", "task": "parse",
             "output_contract": {"title": "str", "sections": "list", "method": "str"}}


def case_digital(tmp: Path) -> list[tuple[str, bool, str]]:
    pdf = tmp / "digital.pdf"
    make_pdf(pdf, pages=3)
    res, log = run(pdf, tmp / "out_digital", BASE_CASE)
    mr = res.get("main_result", {})
    return [
        ("digital: status success", res.get("status") == "success", f"status={res.get('status')}"),
        ("digital: sections found", len(mr.get("sections", [])) >= 2, f"sections={len(mr.get('sections', []))}"),
        ("digital: blocks extracted", len(mr.get("blocks", [])) > 5, f"blocks={len(mr.get('blocks', []))}"),
        ("digital: contract filled", all(k in res.get("contract", {}) for k in BASE_CASE["output_contract"]),
         f"contract={list(res.get('contract', {}))}"),
        ("digital: brief emitted", len(res.get("brief", "")) > 50, f"brief={len(res.get('brief', ''))}"),
    ]


def case_unknown_contract(tmp: Path) -> list[tuple[str, bool, str]]:
    pdf = tmp / "digital.pdf"
    if not pdf.exists():
        make_pdf(pdf, pages=2)
    odd = {"case_id": "t2", "task": "parse",
           "output_contract": {"paper_title": "str", "hyperparameters": "list",
                               "novel_field_xyz": "str", "作者": "list"}}
    res, _ = run(pdf, tmp / "out_odd", odd)
    filled = res.get("contract", {})
    prov = res.get("contract_provenance", {})
    missing = [k for k in odd["output_contract"] if k not in filled]
    return [
        ("unknown contract: every field present", not missing, f"missing={missing}"),
        ("unknown contract: provenance recorded", len(prov) == len(odd["output_contract"]),
         f"provenance={len(prov)}"),
        ("unknown contract: unresolved field is null, not invented",
         filled.get("novel_field_xyz") in (None, "", [], {}), f"value={filled.get('novel_field_xyz')!r}"),
    ]


def case_encrypted(tmp: Path) -> list[tuple[str, bool, str]]:
    pdf = tmp / "locked.pdf"
    make_pdf(pdf, pages=1, encrypt=True)
    res, log = run(pdf, tmp / "out_locked", BASE_CASE)
    blob = json.dumps(res, ensure_ascii=False).lower()
    return [
        ("encrypted: status failed", res.get("status") == "failed", f"status={res.get('status')}"),
        ("encrypted: reason reported", any(w in blob for w in ("password", "encrypt", "密码", "加密")),
         "no reason in result.json"),
        ("encrypted: no fabricated blocks", not res.get("main_result", {}).get("blocks"), "blocks emitted"),
    ]


def case_blank(tmp: Path) -> list[tuple[str, bool, str]]:
    pdf = tmp / "blank.pdf"
    make_pdf(pdf, pages=1, blank=True)
    res, _ = run(pdf, tmp / "out_blank", BASE_CASE, ["--ocr", "never"])
    return [
        ("blank: not reported as success", res.get("status") != "success", f"status={res.get('status')}"),
        ("blank: no invented text", not res.get("main_result", {}).get("blocks"), "blocks emitted"),
        ("blank: uncertainty recorded", bool(res.get("uncertainties")), "uncertainties empty"),
    ]


def case_missing(tmp: Path) -> list[tuple[str, bool, str]]:
    res, _ = run(None, tmp / "out_missing", BASE_CASE)
    return [
        ("no pdf: status failed", res.get("status") == "failed", f"status={res.get('status')}"),
        ("no pdf: reason names the missing input", "pdf" in json.dumps(res, ensure_ascii=False).lower(),
         "reason does not mention pdf"),
    ]


def case_budget(tmp: Path) -> list[tuple[str, bool, str]]:
    pdf = tmp / "long.pdf"
    make_pdf(pdf, pages=20)
    res, _ = run(pdf, tmp / "out_budget", BASE_CASE, ["--budget-s", "15"])
    pages = res.get("quality", {}).get("pages")
    notes = " ".join(res.get("uncertainties", []))
    return [
        ("budget: still returns success", res.get("status") == "success", f"status={res.get('status')}"),
        ("budget: page count capped", isinstance(pages, int) and pages < 20, f"pages={pages}"),
        ("budget: cap disclosed", "budget" in notes.lower(), notes[:80] or "no note"),
    ]


CASES = {
    "digital": case_digital,
    "contract": case_unknown_contract,
    "encrypted": case_encrypted,
    "blank": case_blank,
    "missing": case_missing,
    "budget": case_budget,
}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Negative-first regression suite.")
    ap.add_argument("--case", choices=sorted(CASES), default=None)
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args(argv)

    names = [args.case] if args.case else list(CASES)
    tmp = Path(tempfile.mkdtemp(prefix="pdfskill-tests-"))
    total = passed = 0
    failed_lines = []
    try:
        for name in names:
            checks = CASES[name](tmp)
            for label, ok, detail in checks:
                total += 1
                passed += bool(ok)
                mark = "PASS" if ok else "FAIL"
                if not ok:
                    failed_lines.append(f"{label} — {detail}")
                if args.verbose or not ok:
                    print(f"[{mark}] {label}" + ("" if ok else f"  ({detail})"))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print(f"\n{passed}/{total} checks passed")
    for line in failed_lines:
        print("  FAIL:", line)
    return 0 if passed == total else 1


if __name__ == "__main__":
    raise SystemExit(main())
