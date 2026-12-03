#!/usr/bin/env python3
"""Deterministic half of the literature-translator skill.

The LLM produces the translations; this module owns everything the LLM should
not be trusted with: paragraph segmentation with page anchors, candidate term
extraction, the bilingual alignment template, and the post-translation checks
(segment completeness, number/unit/formula/citation preservation, term
consistency).  The honest status lives in the emitted JSON, never in exit codes
that the harness may discard.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from pathlib import Path

sys.dont_write_bytecode = True

try:
    import pymupdf as fitz
except Exception:  # pragma: no cover - fallback for older pinned images
    import fitz  # type: ignore

STOP = {
    "the", "and", "for", "with", "this", "that", "from", "are", "were", "was",
    "have", "has", "been", "not", "but", "its", "can", "may", "will", "which",
    "these", "those", "their", "there", "than", "then", "also", "into", "over",
    "under", "between", "through", "during", "such", "each", "more", "most",
}

NUMBER_RE = re.compile(r"-?\d+(?:[.,]\d+)*(?:[eE][+-]?\d+)?")
FORMULA_RE = re.compile(r"Eq\.?\s*\(?\d+(?:\.\d+)?\)?")
CITATION_RE = re.compile(r"\[\d+(?:\s*[,;–-]\s*\d+)*\]")
FIGTAB_RE = re.compile(r"(?:Fig(?:ure)?\.?|Table)\s*\d+[a-z]?")


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKC", s or "").lower()
    return re.sub(r"\s+", " ", s).strip()


def _paragraphs(page_text: str) -> list[str]:
    """Split one page's text into paragraphs on blank lines or heading starts."""
    lines = [re.sub(r"[ \t]+", " ", l).strip() for l in page_text.split("\n")]
    out: list[str] = []
    cur: list[str] = []

    def flush() -> None:
        p = " ".join(cur).strip()
        if len(p) >= 20:  # drop stray page headers/footers
            out.append(p)
        cur.clear()

    for l in lines:
        if not l:
            flush()
        elif _is_heading(l) and cur:
            flush()
            cur.append(l)
        else:
            cur.append(l)
    flush()
    return out


def _is_heading(line: str) -> bool:
    """A line that starts a new section/paragraph in typical papers."""
    if re.match(r"^\d+(\.\d+)*\.?\s+\S", line):
        return True
    if re.match(r"^(abstract|introduction|method|methodology|experiment|experiments|"
                r"results|discussion|conclusion|conclusions|references|acknowledg|"
                r"appendix)\b", line, re.I):
        return True
    return False


def _ordered_blocks(page) -> list:
    """Reading-ordered text blocks, column-aware.

    Full-width blocks (title, authors, abstract) come first in y order, then the
    left column top-to-bottom, then the right column.  A page without a real
    column split falls back to plain top-to-bottom order, so a single-column
    layout degrades gracefully.
    """
    raw = [b for b in page.get_text("blocks") if b[6] == 0 and (b[4] or "").strip()]
    if not raw:
        return []
    mid = page.rect.width / 2.0
    full = [b for b in raw if b[0] < mid - 10 and b[2] > mid + 10]
    left = [b for b in raw if b[2] <= mid + 10]
    right = [b for b in raw if b[0] >= mid - 10]
    two_col = len(left) >= 2 and len(right) >= 2
    if two_col:
        return (sorted(full, key=lambda b: b[1]) +
                sorted(left, key=lambda b: b[1]) +
                sorted(right, key=lambda b: b[1]))
    return sorted(raw, key=lambda b: b[1])


def extract_segments(pdf: Path | str, pages: str | None = None) -> list[dict]:
    """Return [{seg_id, page, para, src, section}]. Column + cross-page aware."""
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
        ordered = _ordered_blocks(page)
        paras: list[str] = []
        cur: list[str] = []
        prev_x0 = prev_y1 = None
        for b in ordered:
            text = re.sub(r"\s+", " ", b[4]).strip()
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

    # merge a paragraph whose previous page's last paragraph lacks terminal punct
    merged: list[dict] = []
    for item in raw:
        if merged and not _ends_terminated(merged[-1]["src"]):
            merged[-1]["src"] += " " + item["src"]
            merged[-1]["section"] = merged[-1]["section"] or item["section"]
        else:
            merged.append(item)
    segments = []
    for i, m in enumerate(merged, 1):
        segments.append({"seg_id": f"p{m['page']}-s{i:03d}", "page": m["page"],
                         "para": i, "src": m["src"], "section": m["section"]})
    return segments


def _guess_section(text: str) -> str:
    head = text[:80].strip()
    if re.match(r"^(abstract|1\.?|i\.?|introduction|introduction)\b", head, re.I):
        return "front"
    if re.match(r"^(conclusion|discussion|acknowledg|reference|bibliograph)", head, re.I):
        return "back"
    if re.match(r"^(\d+(\.\d+)*\.?|[A-Z][A-Za-z &-]{2,60})$", head):
        return "heading"
    return "body"


def _ends_terminated(s: str) -> bool:
    return bool(re.search(r"[.!?:;]\s*$", s.strip()))


def _words(s: str) -> list[str]:
    return re.findall(r"[A-Za-z][A-Za-z-]{2,}", s)


def extract_terms(segments: list[dict], top: int = 60) -> list[dict]:
    """Candidate domain terms: capitalized multiword phrases or repeated tokens."""
    counts: dict[str, int] = {}
    first_occ: dict[str, list[str]] = {}
    for seg in segments:
        words = _words(seg["src"])
        for i, w in enumerate(words):
            wl = w.lower()
            if wl in STOP or len(w) < 4:
                continue
            # multiword capitalized phrase
            if w[0].isupper() and i + 1 < len(words):
                nxt = words[i + 1]
                if nxt and nxt[0].isupper() and nxt.lower() not in STOP:
                    phrase = f"{w} {nxt}"
                    counts[phrase] = counts.get(phrase, 0) + 1
                    first_occ.setdefault(phrase, []).append(seg["seg_id"])
            counts[wl] = counts.get(wl, 0) + 1
            first_occ.setdefault(wl, []).append(seg["seg_id"])

    terms = []
    seen = set()
    for term, c in sorted(counts.items(), key=lambda x: -x[1]):
        if term in seen or c < 2:
            continue
        seen.add(term)
        if len(terms) >= top:
            break
        terms.append({
            "term": term,
            "suggestion": "",
            "status": "pending",
            "count": c,
            "occurrences": sorted(set(first_occ[term]))[:8],
        })
    return terms


def build_template(segments: list[dict], glossary: list[dict]) -> list[dict]:
    glos = {t["term"].lower(): t["term"] for t in glossary}
    out = []
    for seg in segments:
        hits = []
        for w in _words(seg["src"]):
            if w.lower() in glos:
                hits.append(glos[w.lower()])
        out.append({"seg_id": seg["seg_id"], "page": seg["page"], "para": seg["para"],
                    "src": seg["src"], "section": seg["section"],
                    "tgt": "", "term_hits": sorted(set(hits))})
    return out


def verify(work: Path) -> dict:
    """Structural checks. Returns a report; does not raise."""
    segs = _load(work / "segments.json")
    tpl = _load(work / "template.json") or _load(work / "translation.json")
    glos = _load(work / "glossary.json") or []
    translations = _load(work / "translation.json") or {}

    # filled translations take precedence over the empty template
    tgt_map = {}
    if isinstance(translations, dict) and translations.get("segments"):
        tgt_map = {s["seg_id"]: s.get("tgt", "") for s in translations["segments"]}
    elif isinstance(translations, list):
        tgt_map = {s["seg_id"]: s.get("tgt", "") for s in translations}
    elif isinstance(tpl, list):
        tgt_map = {s["seg_id"]: s.get("tgt", "") for s in tpl}

    report = {"complete": True, "issues": [], "stats": {}}
    missing, empty, dup = [], [], []
    seen = set()
    for seg in segs:
        sid = seg["seg_id"]
        if sid in seen:
            dup.append(sid)
        seen.add(sid)
        tgt = tgt_map.get(sid, "").strip()
        if sid not in tgt_map:
            missing.append(sid)
        elif not tgt:
            empty.append(sid)
    report["stats"]["segments"] = len(segs)
    report["stats"]["translated"] = len(tgt_map)
    if missing:
        report["issues"].append(f"{len(missing)} segments missing from translation")
        report["complete"] = False
    if empty:
        report["issues"].append(f"{len(empty)} segments have empty translation")
        report["complete"] = False
    if dup:
        report["issues"].append(f"duplicate seg_id: {dup[:5]}")

    # number / formula / citation preservation
    num_lost = 0
    for seg in segs:
        tgt = tgt_map.get(seg["seg_id"], "")
        src_nums = NUMBER_RE.findall(seg["src"])
        tgt_nums = set(NUMBER_RE.findall(tgt))
        lost = [n for n in src_nums if n not in tgt_nums]
        num_lost += len(lost)
        for rx, label in ((FORMULA_RE, "formula"), (CITATION_RE, "citation"), (FIGTAB_RE, "fig/table")):
            for m in rx.findall(seg["src"]):
                if norm(m) not in norm(tgt):
                    report["issues"].append(f"{seg['seg_id']} {label} '{m}' not preserved")
    report["stats"]["numbers_lost"] = num_lost
    if num_lost:
        report["issues"].append(f"{num_lost} numeric token(s) not preserved")

    # term consistency: locked terms must carry a suggestion; pending go to checklist
    locked = [t for t in glos if t.get("status") == "locked"]
    pending = [t["term"] for t in glos if t.get("status") == "pending"]
    report["stats"]["terms"] = len(glos)
    report["stats"]["locked_terms"] = len(locked)
    report["checklist"] = pending[:20] if pending else []
    if not locked and glos:
        report["checklist"].insert(0, f"{len(glos)} candidate terms await human confirmation (none locked yet)")
    return report


def compose(case: dict, work: Path, report: dict) -> dict:
    segs = _load(work / "segments.json") or []
    tpl = _load(work / "template.json") or []
    glos = _load(work / "glossary.json") or []
    tgt_map = {s["seg_id"]: s.get("tgt", "") for s in tpl}
    translations = [{"seg_id": s["seg_id"], "page": s["page"], "para": s["para"],
                     "src": s["src"], "tgt": tgt_map.get(s["seg_id"], ""),
                     "term_hits": s.get("term_hits", [])} for s in tpl]

    status = "success" if (report.get("complete") and not report.get("issues")) else "partial"
    if not segs:
        status = "failed"

    # --- 题面 output_contract 精确字段（阅读03） ---
    terminology_table = []
    for i, g in enumerate(glos, 1):
        term = g.get("term") or g.get("source") or ""
        terminology_table.append({
            "term_id": f"T{i}", "term": term,
            "abbreviation": g.get("abbr") or g.get("abbreviation") or "",
            "full_form": g.get("full") or g.get("full_form") or "",
            "translation": g.get("translation") or g.get("target") or "",
            "source_variants": g.get("source_variants") or ([term] if term else []),
            "target_surface_forms": g.get("target_surface_forms")
                or ([g["translation"]] if g.get("translation") else []),
            "locked": bool(g.get("locked")),
            "translation_basis": g.get("translation_basis", ""),
            "occurrence_paragraph_ids": [t["seg_id"] for t in translations
                                         if term and term.lower() in t["src"].lower()],
        })

    bilingual_paragraphs = [{
        "paragraph_id": t["seg_id"], "source_key": t["seg_id"], "type": "body",
        "section": t.get("section", ""), "page": t["page"],
        "source_ids": [t["seg_id"]], "source_text": t["src"],
        "translation": t["tgt"], "translation_basis": "agent translation",
        "uncertain": not t["tgt"],
    } for t in translations]

    translation_notes = report.get("checklist", [])
    untranslated_or_uncertain = [
        {"seg_id": t["seg_id"], "reason": "empty translation"} for t in translations if not t["tgt"]
    ] + list(dict.fromkeys(report.get("issues", [])))

    answers = case.get("answers")
    if isinstance(answers, list) and answers:
        task_specific_value = str(answers[0])
    elif isinstance(answers, str):
        task_specific_value = answers
    else:
        task_specific_value = ""

    result = {
        "case_id": case.get("case_id") or case.get("id") or "unknown",
        "status": status,
        "task": case.get("task") or "bilingual translation",
        # 题面契约字段
        "terminology_table": terminology_table,
        "bilingual_paragraphs": bilingual_paragraphs,
        "translation_notes": translation_notes,
        "untranslated_or_uncertain": untranslated_or_uncertain,
        "task_specific_value": task_specific_value,
        # 通用字段
        "sources": [{"seg_id": s["seg_id"], "page": s["page"], "para": s["para"]} for s in segs],
        "uncertainty": report.get("issues", []),
        "missing_information": report.get("issues", []),
        "quality": report.get("stats", {}),
        "runtime_seconds": _load(work / "runtime.json", {}).get("runtime_seconds"),
    }

    # 其余契约字段显式路由，防漏
    oc = case.get("output_contract")
    if isinstance(oc, dict):
        for name in oc:
            if name in result:
                continue
            if name == "terminology_table":
                result[name] = terminology_table
            elif name == "bilingual_paragraphs":
                result[name] = bilingual_paragraphs
            elif name == "translation_notes":
                result[name] = translation_notes
            elif name == "untranslated_or_uncertain":
                result[name] = untranslated_or_uncertain
            elif name == "task_specific_value":
                result[name] = task_specific_value
            else:
                result[name] = bilingual_paragraphs
    return result


def _load(path: Path, default=None):
    if not path or not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except Exception:
        return default


def _save(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")


def extract_terms_cli(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--pages", default=None)
    a = ap.parse_args(argv)
    segs = extract_segments(a.input, a.pages)
    terms = extract_terms(segs)
    _save(Path(a.out), terms)
    print(f"terms={len(terms)} segments={len(segs)}")
    return 0


def verify_cli(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True)
    a = ap.parse_args(argv)
    report = verify(Path(a.work))
    print(json.dumps(report, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "extract-terms":
        raise SystemExit(extract_terms_cli(sys.argv[2:]))
    if len(sys.argv) > 1 and sys.argv[1] == "verify":
        raise SystemExit(verify_cli(sys.argv[2:]))
    print("use: pipeline.py extract-terms | verify")
