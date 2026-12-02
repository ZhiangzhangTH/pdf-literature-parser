#!/usr/bin/env python3
"""Single entry point: read /input, write /app/output/result.json.

    python /skills/weekly-skill/scripts/main.py
    python scripts/main.py --input ./demo/in --output ./demo/out --work ./demo/work

Without arguments it uses the harness layout (/input, /app/output, /app/work).
The command writes a legal partial result.json before parsing, so a timeout or a
crash still leaves a contract-shaped artifact, then replaces it with the full
result.  Exit code is 0 for every handled outcome; the honest status lives in
result.json (success / partial / failed).
"""
from __future__ import annotations

import sys

sys.dont_write_bytecode = True  # keep the skill directory free of __pycache__

import argparse
import json
import os
import tempfile
import time
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import compose_result  # noqa: E402
import parse_pdf  # noqa: E402

PDF_KEYS = ("pdf", "pdf_path", "file", "path", "input", "material", "materials", "document")
CASE_KEYS = ("case_id", "id", "caseId", "task_id")
ANSWER_FILES = ("answers.json", "work/answers.json")


def load_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except Exception:
        return {}


def discover(input_dir: Path) -> tuple[dict, Path | None, list[str]]:
    """Find case.json, the PDF and any extra notes without assuming file names."""
    notes: list[str] = []
    case: dict = {}
    for name in ("case.json", "input/case.json", "task.json"):
        p = input_dir / name
        if p.exists():
            case = load_json(p)
            break
    if not case:
        for p in sorted(input_dir.rglob("*.json")):
            data = load_json(p)
            if isinstance(data, dict) and any(k in data for k in CASE_KEYS):
                case = data
                notes.append(f"case file inferred: {p.name}")
                break

    pdfs = sorted(input_dir.rglob("*.pdf"))
    chosen: Path | None = None
    for key in PDF_KEYS:
        raw = case.get(key) if isinstance(case, dict) else None
        cand = None
        if isinstance(raw, str):
            cand = Path(raw)
            if not cand.is_absolute():
                cand = input_dir / raw
        elif isinstance(raw, list) and raw and isinstance(raw[0], str):
            cand = input_dir / raw[0]
        if cand and cand.exists() and cand.suffix.lower() == ".pdf":
            chosen = cand
            break
    if chosen is None and pdfs:
        chosen = max(pdfs, key=lambda p: p.stat().st_size)
    if chosen and len(pdfs) > 1:
        notes.append(f"{len(pdfs)} PDFs found; parsed {chosen.name}, others listed in uncertainties")
    return case, chosen, notes


def safe_write(path: Path, payload: dict) -> bool:
    """Write JSON, creating parents; never raise (a read-only output dir is a degradation, not a crash)."""
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
        return True
    except OSError as exc:
        print(f"WARN: cannot write {path}: {exc}", file=sys.stderr)
        return False


def partial_result(out: Path, case_id: str) -> None:
    payload = {
        "case_id": case_id,
        "status": "partial",
        "task": "",
        "answers": [],
        "main_result": {"title": "", "authors": [], "sections": [], "tables": [], "logical_tables": [],
                        "equations": [], "references": [], "figures": [], "running_heads": [], "blocks": [],
                        "markdown": ""},
        "quality": {"pages": 0, "order_violations": 0},
        "sources": [],
        "uncertainties": ["parsing in progress; this file will be replaced when the run finishes"],
        "runtime_seconds": 0.0,
    }
    safe_write(out, payload)


def resolve_work_dir(work_dir: Path, out_dir: Path, notes: list[str]) -> Path:
    """Return the first work directory that can actually be created.

    The harness layout uses /app/work; outside the container that path does not
    exist and mkdir fails, so fall back to the output directory and then to the
    system temp directory instead of aborting the run.
    """
    for cand in (work_dir, out_dir / ".work", Path(tempfile.gettempdir()) / "pdf-literature-parser-work"):
        try:
            cand.mkdir(parents=True, exist_ok=True)
            if cand != work_dir:
                notes.append(f"work directory {work_dir} is not writable; using {cand}")
            return cand
        except Exception:
            continue
    return work_dir


def plan_pages(pdf: Path, budget_s: float, ocr: str) -> tuple[int, int]:
    """Return (page_count, pages_to_parse) under a wall-clock budget.

    Digital pages cost roughly 3 s, OCR pages roughly 12 s; 60% of the budget is
    spent on parsing so the caller keeps time for verification and writing.
    """
    try:
        import pymupdf  # noqa: PLC0415
    except Exception:
        try:
            import fitz as pymupdf  # noqa: PLC0415
        except Exception:
            return 0, 0
    try:
        with pymupdf.open(str(pdf)) as d:
            n = d.page_count
    except Exception:
        return 0, 0
    per_page = 12.0 if ocr == "auto" else 3.0
    cap = max(1, int(budget_s * 0.6 / per_page))
    return n, min(n, cap)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--input", default="/input")
    ap.add_argument("--output", default="/app/output")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--pdf", default=None, help="override PDF discovery")
    ap.add_argument("--ocr", choices=["auto", "never", "force"], default="auto")
    ap.add_argument("--pages", type=int, default=None)
    ap.add_argument("--budget-s", type=float, default=900.0,
                    help="wall-clock budget; parsing is capped so the run always returns a result")
    ap.add_argument("--overlay", action="store_true")
    args = ap.parse_args(argv)

    t0 = time.time()
    input_dir, out_dir, work_dir = Path(args.input), Path(args.output), Path(args.work)
    out_file = out_dir / "result.json"
    case, pdf, notes = discover(input_dir)
    case_id = next((str(case[k]) for k in CASE_KEYS if case.get(k)), "") or (pdf.stem if pdf else "unknown")
    partial_result(out_file, case_id)

    if args.pdf:
        pdf = Path(args.pdf)
    if pdf is None or not pdf.exists():
        payload = load_json(out_file)
        payload.update(status="failed", error="no PDF found under the input directory",
                       uncertainties=[f"no .pdf under {input_dir}"] + notes)
        safe_write(out_file, payload)
        print(f"FAILED: no PDF under {input_dir}; wrote {out_file}")
        return 0

    case_arg = input_dir / "case.json"
    work_dir = resolve_work_dir(work_dir, out_dir, notes)
    parse_dir = work_dir / "parse"
    cmd = ["--input", str(pdf), "--out", str(parse_dir)]
    if case_arg.exists():
        cmd += ["--contract", str(case_arg)]
    cmd += ["--case-id", case_id, "--ocr", args.ocr]
    if args.pages:
        cmd += ["--pages", str(args.pages)]
    elif args.budget_s and args.budget_s > 0:
        total, cap = plan_pages(pdf, args.budget_s, args.ocr)
        if total and cap < total:
            cmd += ["--pages", str(cap)]
            notes.append(f"budget {args.budget_s:.0f}s: parsed the first {cap} of {total} pages")
    if args.overlay:
        cmd += ["--overlay"]

    try:
        rc = parse_pdf.main(cmd)
    except Exception:
        rc = 1
        notes.append("parser raised: " + traceback.format_exc(limit=2).replace("\n", " "))

    answers = None
    for rel in ANSWER_FILES:
        p = work_dir / rel
        if p.exists():
            answers = p
            break
    if answers is None and (input_dir / "answers.json").exists():
        answers = input_dir / "answers.json"

    if rc == 0 and (parse_dir / "document.json").exists():
        argv2 = ["--parse", str(parse_dir), "--out", str(out_file), "--case-id", case_id]
        if case_arg.exists():
            argv2 += ["--case", str(case_arg)]
        if answers:
            argv2 += ["--answers", str(answers)]
        try:
            compose_result.main(argv2)
        except Exception:
            notes.append("compose raised: " + traceback.format_exc(limit=2).replace("\n", " "))

    if not out_file.exists() or load_json(out_file).get("status") == "partial":
        payload = load_json(out_file) if out_file.exists() else {}
        payload.setdefault("case_id", case_id)
        payload.setdefault("main_result", {})
        payload.setdefault("sources", [])
        payload.setdefault("quality", {})
        payload["status"] = "failed"
        parse_res = parse_dir / "result.json"
        if parse_res.exists():
            pr = load_json(parse_res)
            for key in ("error", "reason"):
                if pr.get(key):
                    payload[key] = pr[key]
        stale = [u for u in payload.get("uncertainties", []) if "parsing in progress" not in u]
        payload["uncertainties"] = stale + (notes or ["parsing produced no document"])
        safe_write(out_file, payload)

    payload = load_json(out_file)
    payload["uncertainties"] = [u for u in payload.get("uncertainties", []) if "parsing in progress" not in u]
    if notes:
        payload["uncertainties"].extend(notes)
    payload["runtime_seconds"] = round(time.time() - t0, 2)
    payload.setdefault("input", {})["path"] = str(pdf)
    payload["entry"] = "scripts/main.py"
    safe_write(out_file, payload)

    status = payload.get("status") or "no-result-written"
    print(f"{status} · {out_file} · {payload.get('runtime_seconds', 0)}s · "
          f"blocks={len(payload.get('main_result', {}).get('blocks', []))}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
