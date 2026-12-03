#!/usr/bin/env python3
"""Nanopublication Skill entry point.

Phases:
  1) extract   -> read material, write segments.json + assertions-template.json,
                  emit a partial result.json (status=partial, awaiting draft).
  2) finalize  -> verify the drafted assertions deterministically, compose the
                  full result.json, and export nanopubs.trig.

The harness model fills work/assertions.json between the two phases; the Skill
never invents the semantic content, only its anchors and checks.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import nanopub  # noqa: E402


def _resolve_work_dir(work: str | None) -> Path:
    candidates = []
    if work:
        candidates.append(Path(work))
    candidates.append(Path("/app/work"))
    candidates.append(Path.cwd() / "out" / ".work")
    candidates.append(Path(tempfile.gettempdir()) / "nanopub-work")
    for c in candidates:
        try:
            c.mkdir(parents=True, exist_ok=True)
            return c
        except (PermissionError, OSError):
            continue
    return Path(tempfile.gettempdir()) / "nanopub-work"


def _discover(inp: Path):
    case = {}
    for f in sorted(inp.glob("*.json")):
        if f.name.startswith("case"):
            data = nanopub._load(f)
            if isinstance(data, dict):
                case = data
            break
    pdfs = sorted(inp.glob("*.pdf"))
    texts = sorted(inp.glob("*.txt")) + sorted(inp.glob("*.md"))
    jsons = sorted(f for f in inp.glob("*.json") if not f.name.startswith("case"))
    material = None
    if pdfs:
        material = ("pdf", pdfs[0])
    elif texts:
        material = ("text", texts[0])
    elif jsons:
        material = ("json", jsons[0])
    return case, material


def _load_material(material):
    if material is None:
        return [], "no material found (no PDF / text / json)"
    kind, path = material
    if kind == "pdf":
        segs = nanopub.extract_pdf_segments(path)
        return segs, None if segs else "PDF produced no text segments (possible scanned/no text layer)"
    if kind == "text":
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError as e:
            return [], f"cannot read text material: {e}"
        segs = nanopub.extract_text_segments(text)
        return segs, None if segs else "text material produced no segments"
    # json material: look for a text/markdown/abstract field
    data = nanopub._load(path)
    if isinstance(data, dict):
        for key in ("text", "markdown", "content", "abstract", "body"):
            v = data.get(key)
            if isinstance(v, str) and len(v) >= 40:
                return nanopub.extract_text_segments(v), None
    return [], "json material has no extractable text field"


def _extract(inp: Path, work: Path) -> dict:
    case, material = _discover(inp)
    segs, err = _load_material(material)
    (work / "segments.json").write_text(json.dumps(segs, ensure_ascii=False), encoding="utf-8")
    tpl = nanopub.build_template(segs)
    (work / "assertions-template.json").write_text(json.dumps(tpl, ensure_ascii=False, indent=1), encoding="utf-8")
    (work / "assertions.json").write_text(json.dumps(tpl, ensure_ascii=False, indent=1), encoding="utf-8")
    (work / "case.json").write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")

    status = "partial" if segs else "failed"
    result = {
        "case_id": case.get("case_id", "unknown"),
        "status": status,
        "assertions": [],
        "triples": [],
        "counts": {"assertions": 0, "verified": 0, "unresolved": 0},
        "sources": [{"seg_id": s["seg_id"], "page": s["page"], "para": s["para"], "quote": s["src"][:160]} for s in segs],
        "uncertainty": [] if segs else [err or "no segments"],
        "quality": {"relation_vocabulary": sorted(nanopub.RELATIONS), "checks_passed": False, "checklist": []},
        "export": {"format": "TriG", "file": "/app/output/nanopubs.trig"},
    }
    if not segs:
        result["uncertainty"].append(err or "no material")
    return result


def _finalize(work: Path, out: Path) -> dict:
    case = nanopub._load(work / "case.json") or {}
    report = nanopub.verify(work)
    result = nanopub.compose(case, work, report)
    trig = nanopub.export_trig(report["assertions"], {})
    out.mkdir(parents=True, exist_ok=True)
    (out / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "nanopubs.trig").write_text(trig, encoding="utf-8")
    return result


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input")
    ap.add_argument("--output", default="/app/output")
    ap.add_argument("--work", default=None)
    ap.add_argument("--pdf", help="override material PDF path")
    ap.add_argument("--pages", help="page range, e.g. 1-4")
    ap.add_argument("--finalize", action="store_true")
    args = ap.parse_args(argv)

    inp = Path(args.input)
    out = Path(args.output)
    work = _resolve_work_dir(args.work)

    if args.finalize:
        result = _finalize(work, out)
    else:
        result = _extract(inp, work)
        out.mkdir(parents=True, exist_ok=True)
        (out / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")

    print(f"status={result.get('status')} assertions={result['counts']['assertions']} "
          f"verified={result['counts']['verified']} "
          f"next={'done' if args.finalize else 'fill work/assertions.json, then --finalize'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
