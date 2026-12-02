#!/usr/bin/env python3
"""Compose the platform-facing result.json from a parse directory.

    python compose_result.py --parse out/ --case /input/case.json \
        --answers answers.json --out /app/output/result.json

answers.json is optional (question-answering cases only):

    [{"question": "...", "answer": "...",
      "evidence": [{"quote": "exact words from the paper", "source_id": "p3-b4"}]}]

Each quote is located in the parsed blocks; the page and bbox are attached so
the answer can be checked against the PDF.  Quotes that cannot be found are
kept but flagged, never silently dropped.
"""
from __future__ import annotations

import argparse
import json
import re
import sys

sys.dont_write_bytecode = True  # keep the skill directory free of __pycache__ (sandbox rejects non-text files)
import unicodedata
from pathlib import Path


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKC", s or "").lower().replace("\u00ad", "-")
    return re.sub(r"\s+", " ", re.sub(r"[^0-9a-z\u4e00-\u9fff]+", " ", s)).strip()


def locate(quote: str, blocks: list[dict], tables: list[dict]) -> dict | None:
    q = norm(quote)
    if not q:
        return None
    for b in blocks:
        if q in norm(b.get("text", "")):
            return {"source_id": b["id"], "page": b["page"], "bbox": b["bbox"], "kind": b["type"]}
    for t in tables:
        if q in norm(t.get("markdown", "")) or q in norm(t.get("caption", "")):
            return {"source_id": t["id"], "page": t["page"], "bbox": t["bbox"], "kind": "table"}
    return None


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--parse", required=True, help="directory written by parse_pdf.py")
    ap.add_argument("--case", default=None, help="case.json from the harness")
    ap.add_argument("--answers", default=None)
    ap.add_argument("--out", required=True)
    ap.add_argument("--case-id", default=None)
    args = ap.parse_args(argv)

    parse_dir = Path(args.parse)
    doc = json.loads((parse_dir / "document.json").read_text(encoding="utf-8"))
    case = {}
    if args.case and Path(args.case).exists():
        case = json.loads(Path(args.case).read_text(encoding="utf-8-sig"))
    case_id = args.case_id or case.get("case_id") or case.get("id") or doc["input"]["path"]

    answers_in = []
    if args.answers and Path(args.answers).exists():
        answers_in = json.loads(Path(args.answers).read_text(encoding="utf-8-sig"))
        if isinstance(answers_in, dict):
            answers_in = answers_in.get("answers", [])

    answers, unresolved = [], []
    for a in answers_in:
        ev = []
        for e in a.get("evidence", []):
            loc = locate(e.get("quote", ""), doc["blocks"], doc["tables"])
            if loc:
                ev.append({**e, **loc, "verified": True})
            else:
                ev.append({**e, "verified": False, "note": "quote not found verbatim in the parsed text"})
                unresolved.append(e.get("quote", "")[:80])
        answers.append(
            {
                "question": a.get("question", ""),
                "answer": a.get("answer", ""),
                "evidence": ev,
                "uncertainty": a.get("uncertainty", ""),
            }
        )

    sources = [
        {"id": b["id"], "page": b["page"], "bbox": b["bbox"], "kind": b["type"], "section": b["section"]}
        for b in doc["blocks"]
    ] + [
        {"id": t["id"], "page": t["page"], "bbox": t["bbox"], "kind": "table", "caption": t.get("caption", "")}
        for t in doc["tables"]
    ]

    uncertainties = list(doc.get("uncertainties", []))
    if unresolved:
        uncertainties.append(f"{len(unresolved)} answer quotes could not be located verbatim; see evidence[].verified")

    result = {
        "case_id": case_id,
        "status": doc.get("status", "success"),
        "task": case.get("task") or case.get("instruction") or "document parsing",
        "input": {
            "path": doc["input"]["path"],
            "sha256": doc["input"]["sha256"],
            "pages": doc["input"]["pages"],
        },
        "answers": answers,
        "main_result": {
            "title": doc["metadata"].get("title", ""),
            "authors": [a["name"] for a in doc["metadata"].get("authors", [])],
            "sections": doc["sections"],
            "tables": doc["tables"],
            "logical_tables": doc["logical_tables"],
            "equations": doc["equations"],
            "references": doc["references"],
            "figures": doc["figures"],
            "running_heads": doc["running_heads"],
            "blocks": doc["blocks"],
            "markdown": (parse_dir / "document.md").read_text(encoding="utf-8"),
        },
        "quality": doc["quality"],
        "sources": sources,
        "uncertainties": uncertainties,
        "artifacts": {
            "document_json": str((parse_dir / "document.json").resolve()),
            "document_markdown": str((parse_dir / "document.md").resolve()),
            "quality_json": str((parse_dir / "quality.json").resolve()),
        },
        "runtime_seconds": doc.get("runtime_seconds"),
    }

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"wrote {out} · status={result['status']} · answers={len(answers)} · sources={len(sources)}")
    return 0 if result["status"] != "failed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
