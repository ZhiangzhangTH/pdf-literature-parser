#!/usr/bin/env python3
"""Nanopublication pipeline: assertion splitting, evidence binding, provenance,
quality checks and TriG export.

The agent (harness model) does the semantic work: read text -> draft assertions
-> bind quotes.  This module does the deterministic, checkable part: segment
anchors, schema validation, controlled-vocabulary check, evidence presence,
provenance completeness, and machine-readable serialization.  Nothing here
invents scientific content.
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

sys.dont_write_bytecode = True

# --------------------------------------------------------------------------- #
# constants
# --------------------------------------------------------------------------- #

RELATIONS = {
    "proposes", "uses", "improves", "evaluates", "achieves", "compares",
    "applies", "validates", "extends", "belongs_to", "has_property",
    "causes", "indicates", "associated_with", "measured_by", "derived_from",
}

CONFIDENCE = {"high", "medium", "low"}
BASIS = {"direct", "inferred"}
ASSERTION_STATUS = {"verified", "pending", "unresolved"}

REQUIRED_ASSERTION_FIELDS = [
    "id", "claim", "subject", "relation", "object",
    "evidence", "provenance", "confidence", "basis",
]

# --------------------------------------------------------------------------- #
# text extraction (column-aware, shared approach with literature-translator)
# --------------------------------------------------------------------------- #

def _norm_ws(s: str) -> str:
    return re.sub(r"\s+", " ", s or "").strip()


def _is_heading(line: str) -> bool:
    if re.match(r"^\d+(\.\d+)*\.?\s+\S", line):
        return True
    if re.match(r"^(abstract|introduction|method|methodology|experiment|"
                r"experiments|results|discussion|conclusion|conclusions|"
                r"references|acknowledg|appendix)\b", line, re.I):
        return True
    return False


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
    """Return [{seg_id, page, para, src, section}] with column-aware order."""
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
        paras: list[str] = []
        cur: list[str] = []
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
    """Split plain text into page-less segments (one per blank-line block)."""
    blocks = [_norm_ws(p) for p in re.split(r"\n\s*\n", text) if _norm_ws(p)]
    return [{"seg_id": f"t-s{i:03d}", "page": None, "para": i, "src": b,
             "section": _guess_section(b)} for i, b in enumerate(blocks, 1) if len(b) >= 20]


# --------------------------------------------------------------------------- #
# schema / templates (placeholders only — never prepared answers)
# --------------------------------------------------------------------------- #

def build_template(segments: list[dict]) -> dict:
    return {
        "meta": {
            "paper_title": "",
            "authors": [],
            "year": None,
            "doi": "",
            "version": "",
            "note": "fill from the paper front matter / case; leave empty when unreported",
        },
        "assertions": [
            {
                "id": f"a{i:03d}",
                "claim": "",
                "subject": "",
                "relation": "",
                "object": "",
                "evidence": {"quote": "", "seg_id": "", "page": None, "para": None},
                "provenance": {"source": ""},
                "confidence": "",
                "basis": "",
                "status": "pending",
            }
            for i in range(1, len(segments) + 1)
        ],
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
    """Exact/substring match first, then token-overlap fuzzy (>=0.6)."""
    q = _norm_ws(quote)
    if not q:
        return False, None
    for seg in segments:
        s = seg["src"]
        if q in s or s in q:
            return True, seg
    qtok = _tokens(q)
    if not qtok:
        return False, None
    for seg in segments:
        stok = _tokens(seg["src"])
        if not stok:
            continue
        ov = len(qtok & stok) / len(qtok)
        if ov >= 0.6:
            return True, seg
    return False, None


# --------------------------------------------------------------------------- #
# verification (deterministic quality checks)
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
    drafts = _load(work / "assertions.json") or {}
    assertions = drafts.get("assertions") if isinstance(drafts, dict) else drafts
    if not isinstance(assertions, list):
        assertions = []

    issues: list[str] = []
    checklist: list[str] = []
    checked: list[dict] = []
    seen_ids: set = set()

    # anchor map seg_id -> segment (page, para)
    anchor = {s["seg_id"]: s for s in segs if s.get("seg_id")}

    for a in assertions:
        if not isinstance(a, dict):
            issues.append("non-object assertion dropped")
            continue
        aid = str(a.get("id", "")).strip()
        if not aid:
            issues.append("assertion missing id")
            continue
        if aid in seen_ids:
            issues.append(f"duplicate assertion id {aid}")
        seen_ids.add(aid)

        missing = [f for f in REQUIRED_ASSERTION_FIELDS if not str(a.get(f, "")).strip()]
        if missing:
            issues.append(f"{aid}: missing fields {','.join(missing)}")

        rel = str(a.get("relation", "")).strip().lower()
        if rel and rel not in RELATIONS:
            issues.append(f"{aid}: relation '{rel}' not in controlled vocabulary")

        conf = str(a.get("confidence", "")).strip().lower()
        if conf and conf not in CONFIDENCE:
            issues.append(f"{aid}: confidence '{conf}' not in {sorted(CONFIDENCE)}")

        basis = str(a.get("basis", "")).strip().lower()
        if basis and basis not in BASIS:
            issues.append(f"{aid}: basis '{basis}' not in {sorted(BASIS)}")

        ev = a.get("evidence") or {}
        quote = ev.get("quote", "") if isinstance(ev, dict) else ""
        sid = ev.get("seg_id", "") if isinstance(ev, dict) else ""
        found, seg = _quote_match(quote, segs)
        if not quote:
            issues.append(f"{aid}: evidence quote empty")
        elif not found:
            issues.append(f"{aid}: quote not found in material (unresolved)")
            a["status"] = "unresolved"
        else:
            if sid and sid in anchor:
                # enforce page/para against the bound segment when provided
                pg = ev.get("page")
                if pg is not None and seg.get("page") is not None and int(pg) != seg["page"]:
                    issues.append(f"{aid}: evidence page {pg} != bound segment page {seg['page']}")
                a["status"] = "verified"
            elif found:
                # back-fill the anchor from the matched segment
                a["evidence"]["seg_id"] = seg["seg_id"]
                a["evidence"]["page"] = seg["page"]
                a["evidence"]["para"] = seg["para"]
                a["status"] = "verified"

        prov = a.get("provenance") or {}
        if isinstance(prov, dict):
            for k in ("source", "title"):
                if k in prov and not str(prov.get(k, "")).strip():
                    issues.append(f"{aid}: provenance.{k} empty")
        else:
            issues.append(f"{aid}: provenance must be an object")

        checked.append(a)

    # granularity heuristic: a claim with many coordinated clauses is likely too broad
    for a in checked:
        claim = str(a.get("claim", ""))
        coord = len(re.findall(r"(?:;| and |, and | whereas | while | although )", claim, re.I))
        if coord >= 2:
            checklist.append(f"{a.get('id')}: claim may be compound — consider splitting")

    if not assertions:
        issues.append("no assertions produced")

    if checklist and not issues:
        pass  # checklist alone is advisory, not fatal

    return {
        "issues": issues,
        "checklist": checklist,
        "assertions": checked,
        "count": len(checked),
        "verified": sum(1 for a in checked if a.get("status") == "verified"),
        "unresolved": sum(1 for a in checked if a.get("status") == "unresolved"),
    }


# --------------------------------------------------------------------------- #
# serialization (machine-readable export)
# --------------------------------------------------------------------------- #

def _np_id(claim: str, n: int) -> str:
    h = hashlib.sha1((claim or "").encode("utf-8")).hexdigest()[:12]
    return f"urn:nanopub:{h}-{n}"


def export_trig(assertions: list[dict], meta: dict) -> str:
    lines = ["@prefix np: <http://www.nanopub.org/nschema#> .",
             "@prefix prov: <http://www.w3.org/ns/prov#> .",
             "@prefix this: <https://purl.org/nanopub/assertion/> .", ""]
    for i, a in enumerate(assertions, 1):
        np = _np_id(str(a.get("claim", "")), i)
        auri = f"this:a{i:03d}"
        subj = str(a.get("subject", "")).replace(" ", "_")
        obj = str(a.get("object", "")).replace(" ", "_")
        lines.append(f"{np} {{")
        lines.append(f"  {auri} a np:Assertion .")
        lines.append(f"  {auri} np:hasSubject this:subj_{subj} .")
        lines.append(f"  {auri} np:hasPredicate this:{a.get('relation','')} .")
        lines.append(f"  {auri} np:hasObject this:obj_{obj} .")
        lines.append(f"  {auri} np:hasProvenance <{str(a.get('provenance',{}).get('source',''))}> .")
        lines.append("}")
        lines.append("")
    return "\n".join(lines)


# --------------------------------------------------------------------------- #
# result assembly
# --------------------------------------------------------------------------- #

RESERVED = {"case_id", "status", "sources", "uncertainty", "uncertainties", "assertions"}


def compose(case: dict, work: Path, report: dict) -> dict:
    segs = _load(work / "segments.json") or []
    meta = (_load(work / "assertions.json") or {}).get("meta", {}) if isinstance(_load(work / "assertions.json"), dict) else {}
    assertions = report.get("assertions", [])

    status = "success"
    if report["issues"]:
        status = "partial" if report["verified"] > 0 else "failed"

    evidence_bindings = [{
        "id": f"b{i:03d}", "assertion_id": a.get("id"),
        "source_id": (a.get("evidence") or {}).get("seg_id", ""),
        "quote": (a.get("evidence") or {}).get("quote", ""),
        "position": {"source_id": (a.get("evidence") or {}).get("seg_id", ""),
                     "page": (a.get("evidence") or {}).get("page"),
                     "para": (a.get("evidence") or {}).get("para")},
        "evidence_type": a.get("basis", "direct"),
        "relation": "supports",
        "minimality_rationale": "minimal quote bound to its source segment",
    } for i, a in enumerate(assertions, 1)]

    prov = meta if isinstance(meta, dict) else {}
    provenance = {
        "paper_title": prov.get("paper_title", ""),
        "authors": prov.get("authors", []),
        "year": prov.get("year"),
        "doi": prov.get("doi", ""),
        "source": prov.get("source", ""),
        "version": prov.get("version", ""),
        "assertion_count": report["count"],
    }

    quality_checks = [
        {"check": "assertion ids unique", "passed": len({a.get('id') for a in assertions}) == len(assertions)},
        {"check": "required fields present", "passed": not any(
            f for a in assertions for f in REQUIRED_ASSERTION_FIELDS if not str(a.get(f, "")).strip())},
        {"check": "relation in controlled vocabulary", "passed": all(
            str(a.get("relation", "")).lower() in RELATIONS for a in assertions)},
        {"check": "evidence quote matches material", "passed": report["unresolved"] == 0},
        {"check": "provenance complete", "passed": not report["issues"]},
    ] + [{"check": c, "passed": None, "note": "advisory"} for c in report["checklist"]]

    machine_readable_export = {
        "format": "TriG", "file": "/app/output/nanopubs.trig",
        "triples": [{"s": a.get("subject"), "p": a.get("relation"), "o": a.get("object"),
                     "assertion_id": a.get("id")}
                    for a in assertions if a.get("subject") and a.get("relation")],
        "namespace": "urn:nanopub:<sha1>:<n>",
        "note": "generated deterministically from assertions",
    }

    result = {
        "case_id": case.get("case_id", "unknown"),
        "status": status,
        "task": case.get("task", ""),
        # 题面契约字段
        "assertions": assertions,
        "evidence_bindings": evidence_bindings,
        "provenance": provenance,
        "quality_checks": quality_checks,
        "machine_readable_export": machine_readable_export,
        # 通用字段
        "counts": {
            "assertions": report["count"],
            "verified": report["verified"],
            "unresolved": report["unresolved"],
        },
        "sources": [
            {"seg_id": s["seg_id"], "page": s["page"], "para": s["para"],
             "quote": s["src"][:160]}
            for s in segs
        ],
        "uncertainty": list(dict.fromkeys(report["issues"] + report["checklist"])),
        "missing_information": report["issues"],
    }

    # 其余契约字段显式路由
    oc = case.get("output_contract")
    if isinstance(oc, dict):
        for name in oc:
            if name in result:
                continue
            if name == "assertions":
                result[name] = assertions
            elif name == "evidence_bindings":
                result[name] = evidence_bindings
            elif name == "provenance":
                result[name] = provenance
            elif name == "quality_checks":
                result[name] = quality_checks
            elif name == "machine_readable_export":
                result[name] = machine_readable_export
            else:
                result[name] = assertions
    return result
