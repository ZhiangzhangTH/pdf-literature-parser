#!/usr/bin/env python3
"""Knowledge-graph pipeline: entity/relation extraction anchors, controlled
vocabulary checks, evidence binding and graph export.

The harness model does the semantic extraction; this module does the
deterministic, checkable part (segment anchors, vocab, evidence presence,
dangling-relation detection, dedup hints, machine-readable export).
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

sys.dont_write_bytecode = True

ENTITY_TYPES = {
    "paper", "author", "institution", "object", "algorithm", "model",
    "dataset", "metric", "conclusion", "method", "task",
}

RELATIONS = {
    "proposes", "uses", "improves", "applies", "validates", "cites",
    "affiliated_with", "belongs_to", "evaluates", "achieves", "part_of",
    "compares",
}

CONFIDENCE = {"high", "medium", "low"}

REQUIRED_ENTITY_FIELDS = ["id", "name", "type", "evidence"]
REQUIRED_RELATION_FIELDS = ["id", "head", "relation", "tail", "evidence"]

# --------------------------------------------------------------------------- #
# text extraction (column-aware; same approach as nanopub/literature-translator)
# --------------------------------------------------------------------------- #

def _norm_ws(s: str) -> str:
    return re.sub(r"\s+", " ", s or "").strip()


def _is_heading(line: str) -> bool:
    if re.match(r"^\d+(\.\d+)*\.?\s+\S", line):
        return True
    return bool(re.match(r"^(abstract|introduction|method|methodology|experiment|"
                         r"experiments|results|discussion|conclusion|conclusions|"
                         r"references|acknowledg|appendix)\b", line, re.I))


def _ordered_blocks(page) -> list:
    raw = [b for b in page.get_text("blocks") if b[6] == 0 and (b[4] or "").strip()]
    if not raw:
        return []
    mid = page.rect.width / 2.0
    full = [b for b in raw if b[0] < mid - 10 and b[2] > mid + 10]
    left = [b for b in raw if b[2] <= mid + 10]
    right = [b for b in raw if b[0] >= mid - 10]
    if len(left) >= 2 and len(right) >= 2:
        return (sorted(full, key=lambda b: b[1]) +
                sorted(left, key=lambda b: b[1]) +
                sorted(right, key=lambda b: b[1]))
    return sorted(raw, key=lambda b: b[1])


def _ends_terminated(s: str) -> bool:
    return s.rstrip().endswith((".", "?", "!", ":", ";", ")", "]", "}"))


def _guess_section(s: str) -> str:
    if re.match(r"^abstract\b", s, re.I):
        return "abstract"
    if re.match(r"^references\b", s, re.I):
        return "references"
    if re.match(r"^\d+(\.\d+)*\.?\s", s):
        return "heading"
    return "body"


def extract_pdf_segments(pdf: Path | str, pages: str | None = None) -> list[dict]:
    import pymupdf as fitz
    doc = fitz.open(str(pdf))
    page_range = None
    if pages:
        m = re.match(r"(\d+)-(\d+)", pages)
        if m:
            page_range = (int(m.group(1)), int(m.group(2)))
    raw: list[dict] = []
    for pno in range(doc.page_count):
        if page_range and not (page_range[0] <= pno + 1 <= page_range[1]):
            continue
        page = doc[pno]
        paras, cur = [], []
        prev_x0 = prev_y1 = None
        for b in _ordered_blocks(page):
            text = _norm_ws(b[4])
            if not text:
                continue
            col_switch = prev_x0 is not None and abs(b[0] - prev_x0) > 0.25 * page.rect.width
            gap = (b[1] - prev_y1) if prev_y1 is not None else 0
            if cur and (col_switch or _is_heading(text) or gap > 18):
                paras.append(" ".join(cur))
                cur = []
            cur.append(text)
            prev_x0, prev_y1 = b[0], b[3]
        if cur:
            paras.append(" ".join(cur))
        for para in paras:
            if len(para) >= 20:
                raw.append({"page": pno + 1, "src": para, "section": _guess_section(para)})
    doc.close()
    merged: list[dict] = []
    for item in raw:
        if merged and not _ends_terminated(merged[-1]["src"]):
            merged[-1]["src"] += " " + item["src"]
        else:
            merged.append(item)
    return [{"seg_id": f"p{m['page']}-s{i:03d}", "page": m["page"], "para": i,
             "src": m["src"], "section": m["section"]}
            for i, m in enumerate(merged, 1)]


def extract_text_segments(text: str) -> list[dict]:
    blocks = [_norm_ws(p) for p in re.split(r"\n\s*\n", text) if _norm_ws(p)]
    return [{"seg_id": f"t-s{i:03d}", "page": None, "para": i, "src": b,
             "section": _guess_section(b)} for i, b in enumerate(blocks, 1) if len(b) >= 20]


# --------------------------------------------------------------------------- #
# templates
# --------------------------------------------------------------------------- #

def build_template(segments: list[dict]) -> dict:
    return {
        "meta": {"paper_title": "", "authors": [], "year": None, "doi": "",
                 "note": "fill from the paper front matter; leave empty when unreported"},
        "entities": [],
        "relations": [],
        "segment_index": [
            {"seg_id": s["seg_id"], "page": s["page"], "para": s["para"],
             "section": s["section"], "src": s["src"]}
            for s in segments
        ],
    }


# --------------------------------------------------------------------------- #
# evidence matching
# --------------------------------------------------------------------------- #

def _tokens(s: str) -> set:
    return set(re.findall(r"[a-zA-Z0-9]+", (s or "").lower()))


def _quote_match(quote: str, segments: list[dict]) -> tuple[bool, dict | None]:
    q = _norm_ws(quote)
    if not q:
        return False, None
    for seg in segments:
        if q in seg["src"] or seg["src"] in q:
            return True, seg
    qtok = _tokens(q)
    if not qtok:
        return False, None
    for seg in segments:
        stok = _tokens(seg["src"])
        if stok and len(qtok & stok) / len(qtok) >= 0.6:
            return True, seg
    return False, None


# --------------------------------------------------------------------------- #
# verification
# --------------------------------------------------------------------------- #

def _load(path: Path):
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return None


def verify(work: Path) -> dict:
    segs = _load(work / "segments.json") or []
    drafts = _load(work / "graph.json") or {}
    entities = drafts.get("entities") if isinstance(drafts, dict) else []
    relations = drafts.get("relations") if isinstance(drafts, dict) else []
    if not isinstance(entities, list):
        entities = []
    if not isinstance(relations, list):
        relations = []

    issues: list[str] = []
    checklist: list[str] = []
    eids: set = set()
    names: dict[str, list] = {}

    for e in entities:
        if not isinstance(e, dict):
            issues.append("non-object entity dropped")
            continue
        eid = str(e.get("id", "")).strip()
        if not eid:
            issues.append("entity missing id")
            continue
        if eid in eids:
            issues.append(f"duplicate entity id {eid}")
        eids.add(eid)
        missing = [f for f in REQUIRED_ENTITY_FIELDS if not str(e.get(f, "")).strip()]
        if missing:
            issues.append(f"entity {eid}: missing {','.join(missing)}")
        typ = str(e.get("type", "")).strip().lower()
        if typ and typ not in ENTITY_TYPES:
            issues.append(f"entity {eid}: type '{typ}' not in vocabulary")
        nm = _norm_ws(str(e.get("name", ""))).lower()
        if nm:
            names.setdefault(nm, []).append(eid)
        ev = e.get("evidence") or {}
        quote = ev.get("quote", "") if isinstance(ev, dict) else ""
        found, seg = _quote_match(quote, segs)
        if not quote:
            issues.append(f"entity {eid}: evidence quote empty")
        elif not found:
            issues.append(f"entity {eid}: quote not found in material")
        elif isinstance(ev, dict):
            ev.setdefault("seg_id", seg["seg_id"])
            ev.setdefault("page", seg["page"])
            ev.setdefault("para", seg["para"])

    # dedup hint: same normalized name appearing under multiple ids
    for nm, ids in names.items():
        if len(ids) > 1:
            checklist.append(f"entities {','.join(ids)} share name '{nm}' — consider merging")

    for r in relations:
        if not isinstance(r, dict):
            issues.append("non-object relation dropped")
            continue
        rid = str(r.get("id", "")).strip()
        missing = [f for f in REQUIRED_RELATION_FIELDS if not str(r.get(f, "")).strip()]
        if missing:
            issues.append(f"relation {rid or '?'}: missing {','.join(missing)}")
        rel = str(r.get("relation", "")).strip().lower()
        if rel and rel not in RELATIONS:
            issues.append(f"relation {rid}: '{rel}' not in vocabulary")
        for role in ("head", "tail"):
            eid = str(r.get(role, "")).strip()
            if eid and eids and eid not in eids:
                issues.append(f"relation {rid}: {role} '{eid}' not among entity ids")
        ev = r.get("evidence") or {}
        quote = ev.get("quote", "") if isinstance(ev, dict) else ""
        found, seg = _quote_match(quote, segs)
        if not quote:
            issues.append(f"relation {rid}: evidence quote empty")
        elif not found:
            issues.append(f"relation {rid}: quote not found in material")
        elif isinstance(ev, dict):
            ev.setdefault("seg_id", seg["seg_id"])
            ev.setdefault("page", seg["page"])
            ev.setdefault("para", seg["para"])

    if not entities:
        issues.append("no entities produced")
    if not relations:
        checklist.append("no relations produced — graph will contain isolated nodes")

    return {"issues": issues, "checklist": checklist,
            "entities": entities, "relations": relations,
            "n_entities": len(entities), "n_relations": len(relations)}


# --------------------------------------------------------------------------- #
# graph export
# --------------------------------------------------------------------------- #

def _node_id(name: str, n: int) -> str:
    h = hashlib.sha1((name or "").encode("utf-8")).hexdigest()[:10]
    return f"e{h}-{n}"


def export_graph(entities: list[dict], relations: list[dict]) -> dict:
    id2idx = {e.get("id"): i for i, e in enumerate(entities)}
    nodes = [{"id": e.get("id"), "label": e.get("name"), "type": e.get("type"),
              "evidence": e.get("evidence")} for e in entities]
    edges = []
    for r in relations:
        h, t = r.get("head"), r.get("tail")
        if h in id2idx and t in id2idx:
            edges.append({"id": r.get("id"), "source": h, "target": t,
                          "relation": r.get("relation"),
                          "evidence": r.get("evidence")})
    return {"nodes": nodes, "edges": edges,
            "n_nodes": len(nodes), "n_edges": len(edges)}


def export_csv(entities: list[dict], relations: list[dict]) -> str:
    import io
    buf = io.StringIO()
    buf.write("id,name,type,evidence_quote,page,para\n")
    for e in entities:
        ev = e.get("evidence") or {}
        buf.write(",".join(_csv(x) for x in [
            e.get("id"), e.get("name"), e.get("type"), ev.get("quote"),
            ev.get("page"), ev.get("para")]) + "\n")
    buf.write("\nrelation_id,head,relation,tail,evidence_quote,page,para\n")
    for r in relations:
        ev = r.get("evidence") or {}
        buf.write(",".join(_csv(x) for x in [
            r.get("id"), r.get("head"), r.get("relation"), r.get("tail"),
            ev.get("quote"), ev.get("page"), ev.get("para")]) + "\n")
    return buf.getvalue()


def _csv(v) -> str:
    s = "" if v is None else str(v)
    return '"' + s.replace('"', '""') + '"' if any(c in s for c in ',"\n') else s


# --------------------------------------------------------------------------- #
# result assembly
# --------------------------------------------------------------------------- #

def compose(case: dict, work: Path, report: dict) -> dict:
    segs = _load(work / "segments.json") or []
    entities = report["entities"]
    relations = report["relations"]
    graph = export_graph(entities, relations)

    status = "success"
    if report["issues"]:
        status = "partial" if (entities or relations) else "failed"

    source_bindings = []
    for e in entities:
        ev = e.get("evidence") or {}
        source_bindings.append({
            "target_type": "entity", "target_id": e.get("id"),
            "source_id": ev.get("seg_id", ""), "quote": ev.get("quote", ""),
            "page": ev.get("page"), "para": ev.get("para"),
        })
    for r in relations:
        ev = r.get("evidence") or {}
        source_bindings.append({
            "target_type": "relation", "target_id": r.get("id"),
            "source_id": ev.get("seg_id", ""), "quote": ev.get("quote", ""),
            "page": ev.get("page"), "para": ev.get("para"),
        })

    # 题面 questions → queries；无问题时退化为图查询
    questions = case.get("questions") or case.get("queries") or []
    queries = []
    for i, q in enumerate(questions, 1):
        if isinstance(q, str):
            queries.append({"id": f"q{i:02d}", "question": q, "answer": "",
                            "status": "pending", "note": "answer from graph, not fabricated"})
        elif isinstance(q, dict):
            queries.append({"id": f"q{i:02d}", "question": str(q.get("question", q)),
                            "answer": "", "status": "pending"})

    merge_conflict_records = [{
        "record": c, "status": "advisory",
    } for c in report.get("checklist", []) if "merge" in str(c).lower() or "share name" in str(c).lower()]

    graph_export = {
        "format": "JSON graph + CSV",
        "files": ["/app/output/graph.json", "/app/output/graph.csv"],
        "nodes": graph["nodes"], "edges": graph["edges"],
        "n_nodes": graph["n_nodes"], "n_edges": graph["n_edges"],
    }

    result = {
        "case_id": case.get("case_id", "unknown"),
        "status": status,
        "task": case.get("task", ""),
        # 题面契约字段
        "entities": entities,
        "relations": relations,
        "source_bindings": source_bindings,
        "queries": queries,
        "merge_conflict_records": merge_conflict_records,
        "graph_export": graph_export,
        # 通用字段
        "triples": [
            {"s": r.get("head"), "p": r.get("relation"), "o": r.get("tail"),
             "relation_id": r.get("id")}
            for r in relations
        ],
        "counts": {"entities": len(entities), "relations": len(relations),
                   "nodes": graph["n_nodes"], "edges": graph["n_edges"]},
        "sources": [{"seg_id": s["seg_id"], "page": s["page"], "para": s["para"],
                     "quote": s["src"][:160]} for s in segs],
        "uncertainty": list(dict.fromkeys(report["issues"] + report["checklist"])),
        "missing_information": report["issues"],
    }

    oc = case.get("output_contract")
    if isinstance(oc, dict):
        for name in oc:
            if name in result:
                continue
            if name == "entities":
                result[name] = entities
            elif name == "relations":
                result[name] = relations
            elif name == "source_bindings":
                result[name] = source_bindings
            elif name == "queries":
                result[name] = queries
            elif name == "merge_conflict_records":
                result[name] = merge_conflict_records
            elif name == "graph_export":
                result[name] = graph_export
            else:
                result[name] = graph_export
    return result
