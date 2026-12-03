#!/usr/bin/env python3
"""Knowledge-graph Skill entry point.

Phases:
  1) extract  -> read material, write segments.json + graph-template.json,
                 emit partial result.json.
  2) finalize -> verify entities/relations deterministically, compose
                 result.json and export graph.json + graph.csv.

The harness model fills work/graph.json between the two phases.
"""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import kg  # noqa: E402


def _resolve_work_dir(work: str | None) -> Path:
    candidates = []
    if work:
        candidates.append(Path(work))
    candidates.append(Path("/app/work"))
    candidates.append(Path.cwd() / "out" / ".work")
    candidates.append(Path(tempfile.gettempdir()) / "kg-work")
    for c in candidates:
        try:
            c.mkdir(parents=True, exist_ok=True)
            return c
        except (PermissionError, OSError):
            continue
    return Path(tempfile.gettempdir()) / "kg-work"


def _discover(inp: Path):
    case = {}
    for f in sorted(inp.glob("*.json")):
        if f.name.startswith("case"):
            data = kg._load(f)
            if isinstance(data, dict):
                case = data
            break
    pdfs = sorted(inp.glob("*.pdf"))
    texts = sorted(inp.glob("*.txt")) + sorted(inp.glob("*.md"))
    jsons = sorted(f for f in inp.glob("*.json") if not f.name.startswith("case"))
    if pdfs:
        return case, ("pdf", pdfs[0])
    if texts:
        return case, ("text", texts[0])
    if jsons:
        return case, ("json", jsons[0])
    return case, None


def _load_material(material):
    if material is None:
        return [], "no material found"
    kind, path = material
    if kind == "pdf":
        segs = kg.extract_pdf_segments(path)
        return segs, None if segs else "PDF produced no text segments (possible scanned/no text layer)"
    if kind == "text":
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError as e:
            return [], f"cannot read text: {e}"
        segs = kg.extract_text_segments(text)
        return segs, None if segs else "text produced no segments"
    data = kg._load(path)
    if isinstance(data, dict):
        for key in ("text", "markdown", "content", "abstract", "body"):
            v = data.get(key)
            if isinstance(v, str) and len(v) >= 40:
                return kg.extract_text_segments(v), None
    return [], "json material has no extractable text field"


def _extract(inp: Path, work: Path) -> dict:
    case, material = _discover(inp)
    segs, err = _load_material(material)
    (work / "segments.json").write_text(json.dumps(segs, ensure_ascii=False), encoding="utf-8")
    tpl = kg.build_template(segs)
    (work / "graph-template.json").write_text(json.dumps(tpl, ensure_ascii=False, indent=1), encoding="utf-8")
    (work / "graph.json").write_text(json.dumps(tpl, ensure_ascii=False, indent=1), encoding="utf-8")
    (work / "case.json").write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")

    result = {
        "case_id": case.get("case_id", "unknown"),
        "status": "partial" if segs else "failed",
        "entities": [], "relations": [], "triples": [], "graph": {"nodes": [], "edges": [], "n_nodes": 0, "n_edges": 0},
        "counts": {"entities": 0, "relations": 0, "nodes": 0, "edges": 0},
        "sources": [{"seg_id": s["seg_id"], "page": s["page"], "para": s["para"], "quote": s["src"][:160]} for s in segs],
        "uncertainty": [] if segs else [err or "no material"],
        "quality": {"entity_vocabulary": sorted(kg.ENTITY_TYPES),
                    "relation_vocabulary": sorted(kg.RELATIONS),
                    "checks_passed": False, "checklist": []},
        "export": {"format": "JSON graph + CSV", "files": ["/app/output/graph.json", "/app/output/graph.csv"]},
    }
    return result


def _finalize(work: Path, out: Path) -> dict:
    case = kg._load(work / "case.json") or {}
    report = kg.verify(work)
    result = kg.compose(case, work, report)
    out.mkdir(parents=True, exist_ok=True)
    (out / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "graph.json").write_text(json.dumps(result["graph"], ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "graph.csv").write_text(kg.export_csv(report["entities"], report["relations"]), encoding="utf-8")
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

    print(f"status={result.get('status')} entities={result['counts']['entities']} "
          f"relations={result['counts']['relations']} "
          f"next={'done' if args.finalize else 'fill work/graph.json, then --finalize'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
