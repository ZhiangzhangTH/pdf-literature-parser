#!/usr/bin/env python3
"""Single entry point: /input → /app/output/result.json.

    python scripts/main.py                          # extract + template + partial
    python scripts/main.py --finalize               # verify + compose final

Without arguments it uses the harness layout (/input, /app/output, /app/work).
Extraction writes a legal partial result.json first, so a timeout still leaves a
contract-shaped artifact; the honest status lives in result.json.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import traceback
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

import pipeline  # noqa: E402


def resolve_work(work: Path, out: Path, notes: list[str]) -> Path:
    for cand in (work, out / ".work", Path(tempfile.gettempdir()) / "lit-translator-work"):
        try:
            cand.mkdir(parents=True, exist_ok=True)
            if cand != work:
                notes.append(f"work dir {work} not writable; using {cand}")
            return cand
        except Exception:
            continue
    return work


def discover(inp: Path):
    case = {}
    for f in inp.glob("case*.json"):
        try:
            case = json.loads(f.read_text(encoding="utf-8-sig"))
            break
        except Exception:
            continue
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


def load_material_segments(material) -> tuple[list[dict], list[str]]:
    """Return (segments, notes) for a non-PDF material file."""
    kind, path = material
    notes: list[str] = []
    if kind == "text":
        txt = Path(path).read_text(encoding="utf-8-sig", errors="replace")
        paras = [p.strip() for p in txt.split("\n\n") if p.strip() and len(p.strip()) >= 20]
        segs = [{"seg_id": f"t-s{i:03d}", "page": 1, "para": i, "src": p, "section": "body"}
                for i, p in enumerate(paras, 1)]
    else:  # json: accept {"segments":[...]} or {"paragraphs":[...]} or list
        obj = json.loads(Path(path).read_text(encoding="utf-8-sig"))
        items = obj.get("segments") or obj.get("paragraphs") or (obj if isinstance(obj, list) else [])
        segs = []
        for i, it in enumerate(items, 1):
            src = it.get("src") if isinstance(it, dict) else str(it)
            segs.append({"seg_id": it.get("seg_id", f"t-s{i:03d}") if isinstance(it, dict) else f"t-s{i:03d}",
                         "page": (it or {}).get("page", 1) if isinstance(it, dict) else 1,
                         "para": i, "src": src, "section": "body"})
    if not segs:
        notes.append("no paragraphs found in material")
    return segs, notes


def partial_result(out: Path, case_id: str) -> None:
    payload = {
        "case_id": case_id, "status": "partial", "task": "",
        "terminology_table": [], "bilingual_paragraphs": [],
        "translation_notes": [], "untranslated_or_uncertain": [], "task_specific_value": "",
        "sources": [],
        "uncertainty": ["extraction in progress; this file will be replaced"],
        "runtime_seconds": 0.0,
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--input", default="/input")
    ap.add_argument("--output", default="/app/output")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--pdf", default=None)
    ap.add_argument("--pages", default=None)
    ap.add_argument("--ocr", choices=["auto", "never", "force"], default="auto")
    ap.add_argument("--finalize", action="store_true")
    args = ap.parse_args(argv)

    t0 = time.time()
    inp, out, work = Path(args.input), Path(args.output), Path(args.work)
    notes: list[str] = []
    work = resolve_work(work, out, notes)
    out_file = out / "result.json"
    case, material = discover(inp)
    case_id = case.get("case_id") or case.get("id") or "unknown"
    partial_result(out_file, case_id)

    if args.finalize:
        report = pipeline.verify(work)
        result = pipeline.compose(case, work, report)
        result["runtime_seconds"] = round(time.time() - t0, 2)
        result["uncertainties"] = report["issues"] + notes
        out_file.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"wrote {out_file} · status={result['status']} · segments={len(result['translation'])}")
        return 0

    # --- extraction phase ---
    pdf = Path(args.pdf) if args.pdf else None
    if material is None and pdf is None:
        result = json.loads(out_file.read_text(encoding="utf-8"))
        result.update(status="failed", uncertainties=["no PDF or text material under the input directory"] + notes)
        out_file.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"FAILED: no material under {inp}")
        return 0

    try:
        if pdf and pdf.exists():
            segments = pipeline.extract_segments(pdf, args.pages)
        elif material and material[0] == "pdf":
            segments = pipeline.extract_segments(material[1], args.pages)
        else:
            segments, notes = load_material_segments(material)
    except Exception:
        result = json.loads(out_file.read_text(encoding="utf-8"))
        result.update(status="failed", uncertainties=["extraction raised: " + traceback.format_exc(limit=1).replace("\n", " ")] + notes)
        out_file.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"FAILED: extraction error; wrote {out_file}")
        return 0

    terms = pipeline.extract_terms(segments)
    tpl = pipeline.build_template(segments, terms)
    pipeline._save(work / "segments.json", segments)
    pipeline._save(work / "glossary.json", terms)
    pipeline._save(work / "template.json", tpl)
    pipeline._save(work / "translation.json", {"segments": [{"seg_id": s["seg_id"], "tgt": ""} for s in tpl]})

    result = {
        "case_id": case_id, "status": "partial",
        "task": case.get("task") or "bilingual translation",
        "terminology_table": [{"term_id": f"T{i+1}", "term": t.get("term") or t.get("source") or "",
                               "translation": t.get("translation") or "", "locked": bool(t.get("locked"))}
                              for i, t in enumerate(terms)],
        "bilingual_paragraphs": [{"paragraph_id": s["seg_id"], "source_text": s["src"],
                                  "translation": "", "page": s["page"], "para": s["para"],
                                  "section": s["section"], "uncertain": True} for s in tpl],
        "translation_notes": [t.get("term") for t in terms],
        "untranslated_or_uncertain": [],
        "task_specific_value": "",
        "sources": [{"seg_id": s["seg_id"], "page": s["page"], "para": s["para"]} for s in segments],
        "uncertainty": notes,
        "quality": {"segments": len(segments), "terms": len(terms)},
        "runtime_seconds": round(time.time() - t0, 2),
    }
    out_file.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"wrote {out_file} · status=partial · segments={len(segments)} · terms={len(terms)} "
          f"· next: translate template.json, then --finalize")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
