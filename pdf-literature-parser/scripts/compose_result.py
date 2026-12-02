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

sys.path.insert(0, str(Path(__file__).resolve().parent))
import contract  # noqa: E402


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKC", s or "").lower().replace("\u00ad", "-")
    return re.sub(r"\s+", " ", re.sub(r"[^0-9a-z\u4e00-\u9fff]+", " ", s)).strip()


def tokens_of(s: str) -> list[str]:
    return [t for t in norm(s).split() if len(t) > 1]


def make_brief(doc: dict, limit_blocks: int = 12) -> str:
    """Compact markdown for the agent's context: skeleton first, details on demand.

    The full document stays in document.json / main_result; this brief is what an
    agent can afford to read when a single response is capped at 16k tokens.
    """
    meta = doc.get("metadata") or {}
    lines = [f"# {meta.get('title') or 'Untitled'}"]
    authors = [a.get("name") for a in meta.get("authors", []) if a.get("name")]
    if authors:
        lines.append("authors: " + ", ".join(authors[:6]))
    q = doc.get("quality") or {}
    lines.append(f"pages={q.get('pages', doc.get('input', {}).get('pages'))} "
                 f"blocks={len(doc.get('blocks', []))} tables={len(doc.get('tables', []))} "
                 f"equations={len(doc.get('equations', []))} references={len(doc.get('references', []))}")
    secs = doc.get("sections", [])
    if secs:
        lines.append("\n## Sections")
        for s in secs[:20]:
            lines.append(f"- p{s.get('page')} {'#' * int(s.get('level') or 1)} {s.get('title', '')}")
    tabs = doc.get("tables", [])
    if tabs:
        lines.append("\n## Tables")
        for t in tabs[:10]:
            cap = (t.get("caption") or "").strip().replace("\n", " ")[:100]
            rows = t.get("rows") or []
            lines.append(f"- p{t.get('page')} {cap or '(no caption)'} rows={len(rows)}")
    figs = doc.get("figures", [])
    if figs:
        lines.append("\n## Figures")
        for f in figs[:8]:
            lines.append(f"- p{f.get('page')} {(f.get('caption') or '').strip()[:100]}")
    blocks = [b for b in doc.get("blocks", []) if (b.get("text") or "").strip()]
    if blocks:
        lines.append("\n## First blocks")
        for b in blocks[:limit_blocks]:
            lines.append(f"- [{b.get('id')} p{b.get('page')}] {b.get('text', '').strip()[:180]}")
    lines.append("\n(细节用 find_evidence.py --query 按需取，不要整篇读 document.json)")
    return "\n".join(lines)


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


def gate_evidence(quote: str, blocks: list[dict], tables: list[dict]) -> dict:
    """Locate a quote, with fallbacks, and report how it was resolved.

    Strategy order: verbatim in a block -> verbatim in a table cell -> token
    overlap >= 0.7 against one block (marked fuzzy) -> unresolved.  A fuzzy hit
    is never reported as verified, so a paraphrase cannot pass as a quotation.
    """
    exact = locate(quote, blocks, tables)
    if exact:
        return {**exact, "verified": True, "match": "exact"}
    q = set(tokens_of(quote))
    if not q:
        return {"verified": False, "match": "empty", "note": "empty quote"}
    best, best_score = None, 0.0
    for b in blocks:
        bt = set(tokens_of(b.get("text", "")))
        if not bt:
            continue
        score = len(q & bt) / len(q)
        if score > best_score:
            best, best_score = b, score
    if best is not None and best_score >= 0.7:
        return {"source_id": best["id"], "page": best["page"], "bbox": best["bbox"],
                "kind": best["type"], "verified": False, "match": "fuzzy",
                "score": round(best_score, 2),
                "note": "quote is a paraphrase, not a verbatim span"}
    return {"verified": False, "match": "unresolved",
            "note": "quote not found in the parsed text; answer left unverified"}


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
    md_path = parse_dir / "document.md"
    if md_path.exists() and not doc.get("markdown"):
        doc["markdown"] = md_path.read_text(encoding="utf-8")
    case = {}
    if args.case and Path(args.case).exists():
        case = json.loads(Path(args.case).read_text(encoding="utf-8-sig"))
    case_id = args.case_id or case.get("case_id") or case.get("id") or doc["input"]["path"]

    answers_in = []
    if args.answers and Path(args.answers).exists():
        answers_in = json.loads(Path(args.answers).read_text(encoding="utf-8-sig"))
        if isinstance(answers_in, dict):
            answers_in = answers_in.get("answers", [])

    answers, unresolved, fuzzy = [], [], []
    for a in answers_in:
        ev = []
        for e in a.get("evidence", []):
            g = gate_evidence(e.get("quote", ""), doc["blocks"], doc["tables"])
            if g.get("match") == "fuzzy":
                fuzzy.append(e.get("quote", "")[:60])
            if not g.get("verified"):
                unresolved.append(e.get("quote", "")[:80])
            ev.append({**e, **g})
        if ev and all(x.get("verified") for x in ev):
            gate = "verified"
        elif any(x.get("verified") for x in ev):
            gate = "partly-verified"
        else:
            gate = "unverified"
        answers.append(
            {
                "question": a.get("question", ""),
                "answer": a.get("answer", ""),
                "evidence": ev,
                "evidence_gate": gate,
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
        uncertainties.append(f"{len(unresolved)} answer quote(s) could not be located verbatim; see evidence[].match")
    if fuzzy:
        uncertainties.append(f"{len(fuzzy)} answer quote(s) matched only as paraphrase (0.7 token overlap), marked verified=false")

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

    result["brief"] = make_brief(doc)
    filled, contract_prov, contract_notes = contract.fill_contract(case, doc)
    uncertainties = uncertainties + contract_notes
    result["uncertainties"] = uncertainties
    result["contract"] = filled
    result["contract_provenance"] = contract_prov
    for k, v in filled.items():  # contract fields are also exposed at top level
        if k not in contract.RESERVED and k not in result:
            result[k] = v

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"wrote {out} · status={result['status']} · answers={len(answers)} · "
          f"sources={len(sources)} · contract={len(filled)}")
    return 0 if result["status"] != "failed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
