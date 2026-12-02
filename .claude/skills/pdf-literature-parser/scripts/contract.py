#!/usr/bin/env python3
"""Fill an unknown output_contract from the parsed document.

The harness declares the fields it wants in ``case.json``; the names differ from
case to case (``paper_title``, ``标题``, ``key_findings``, ``method_parameters``
...).  This module reads the contract at run time, routes every field to an
extractor by name semantics, and falls back to a keyword-ranked excerpt so a
field is never silently empty.  Every value carries provenance (block or table
ids with page numbers) and a confidence label, so a low-confidence guess stays
visible instead of being mistaken for an extracted fact.

    python contract.py --parse out/ --case /input/case.json
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from pathlib import Path

sys.dont_write_bytecode = True

RESERVED = {
    "case_id", "status", "task", "input", "answers", "main_result", "quality",
    "sources", "uncertainties", "artifacts", "runtime_seconds", "contract",
    "contract_provenance", "error", "reason",
}

# (rule, extractor name).  The first rule whose pattern matches the field name wins.
RULES = [
    (r"title|题名|标题|题目", "title"),
    (r"author|作者|writer", "authors"),
    (r"abstract|摘要|summary", "abstract"),
    (r"keyword|关键词|index term", "keywords"),
    (r"doi|期刊|journal|会议|venue|published|year|年份|发表", "bibliographic"),
    (r"section|章节|目录|结构|structure|outline|heading", "sections"),
    (r"table|表格|表", "tables"),
    (r"figure|图\d|插图|caption|题注", "figures"),
    (r"equation|formula|公式|数学", "equations"),
    (r"reference|bibliograph|citation|参考文献|引文", "references"),
    (r"parameter|hyper|超参|参数|learning rate|batch|配置", "parameters"),
    (r"dataset|corpus|数据集|语料", "datasets"),
    (r"metric|evaluation|指标|评价|accuracy|f1", "metrics"),
    (r"method|approach|技术路线|方法|模型结构|model", "method"),
    (r"experiment|实验|setting|setup", "experiment"),
    (r"result|finding|结果|发现|观察", "results"),
    (r"conclusion|结论|summary of find", "conclusions"),
    (r"limitation|局限|不足|threat", "limitations"),
    (r"contribution|贡献|创新点|novelty", "contributions"),
    (r"background|motivation|背景|动机|intro", "background"),
    (r"problem|question|研究问题|任务", "problem"),
]

SECTION_HINTS = {
    "abstract": r"abstract|摘要",
    "method": r"method|approach|model|方法|模型|架构",
    "experiment": r"experiment|evaluation|setup|实验|设置",
    "results": r"result|finding|analysis|结果|分析",
    "conclusions": r"conclusion|concluding|结论|总结",
    "limitations": r"limitation|discussion|局限|讨论",
    "contributions": r"contribution|贡献|创新",
    "background": r"introduction|background|motivation|引言|背景",
    "problem": r"introduction|problem|task|引言|问题",
}


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKC", s or "").lower()
    return re.sub(r"\s+", " ", re.sub(r"[^0-9a-z\u4e00-\u9fff]+", " ", s)).strip()


def tokens(s: str) -> list[str]:
    return [t for t in norm(s).split() if len(t) > 1]


def _blocks_text(blocks: list[dict], limit: int = 1600) -> str:
    out, size = [], 0
    for b in blocks:
        t = (b.get("text") or "").strip()
        if not t:
            continue
        out.append(t)
        size += len(t)
        if size >= limit:
            break
    return " ".join(out)[:limit]


def _section_blocks(doc: dict, pattern: str) -> list[dict]:
    sel = []
    for b in doc.get("blocks", []):
        sec = norm(b.get("section") or "")
        if sec and re.search(pattern, sec):
            sel.append(b)
    return sel


def _section_spans(doc: dict, pattern: str) -> list[dict]:
    """Section records (heading + page range) whose title matches the pattern."""
    out = []
    for s in doc.get("sections", []):
        if re.search(pattern, norm(s.get("title") or "")):
            out.append({"title": s.get("title", ""), "page": s.get("page"),
                        "level": s.get("level"), "id": s.get("id")})
    return out


def _provenance(items: list[dict], limit: int = 6) -> list[dict]:
    prov = []
    for b in items[:limit]:
        prov.append({"id": b.get("id"), "page": b.get("page"), "bbox": b.get("bbox")})
    return prov


def _regex_hits(text: str, pattern: str, limit: int = 30) -> list[str]:
    hits, seen = [], set()
    for m in re.finditer(pattern, text, re.I):
        s = re.sub(r"\s+", " ", m.group(0)).strip(" ,;.")
        if s.lower() in seen:
            continue
        seen.add(s.lower())
        hits.append(s[:200])
        if len(hits) >= limit:
            break
    return hits


def extract(name: str, doc: dict) -> tuple[object, list[dict], str, str]:
    """Return (value, provenance, confidence, how)."""
    key = norm(name)
    which = None
    for rule, fn in RULES:
        if re.search(rule, key):
            which = fn
            break
    md = doc.get("markdown") or ""
    meta = doc.get("metadata") or {}

    if which == "title":
        return meta.get("title", ""), [], ("high" if meta.get("title") else "low"), "metadata"
    if which == "authors":
        names = [a.get("name") for a in meta.get("authors", []) if a.get("name")]
        return names, [], ("high" if names else "low"), "metadata"
    if which == "abstract":
        bl = _section_blocks(doc, SECTION_HINTS["abstract"])
        if bl:
            return _blocks_text(bl), _provenance(bl), "high", "section:abstract"
        head = [b for b in doc.get("blocks", [])[:12]]
        return _blocks_text(head), _provenance(head), "low", "first-blocks fallback"
    if which == "keywords":
        hits = _regex_hits(md, r"(?:keywords?|关键词)\s*[:：]?\s*[^\n]{0,200}")
        return hits or [], [], ("medium" if hits else "low"), "regex:keywords"
    if which == "bibliographic":
        return ({"title": meta.get("title", ""), "doi": meta.get("doi", ""),
                 "year": meta.get("year"), "venue": meta.get("venue", "")},
                [], "medium", "metadata")
    if which == "sections":
        secs = [{"title": s.get("title", ""), "page": s.get("page"), "level": s.get("level")}
                for s in doc.get("sections", [])]
        return secs, [], ("high" if secs else "low"), "sections"
    if which == "tables":
        tabs = [{"id": t.get("id"), "page": t.get("page"), "caption": t.get("caption", ""),
                 "markdown": t.get("markdown", "")} for t in doc.get("tables", [])]
        return tabs, [], ("high" if tabs else "low"), "tables"
    if which == "figures":
        figs = [{"id": f.get("id"), "page": f.get("page"), "caption": f.get("caption", "")}
                for f in doc.get("figures", [])]
        return figs, [], ("high" if figs else "low"), "figures"
    if which == "equations":
        eqs = [{"id": e.get("id"), "page": e.get("page"), "latex": e.get("latex", e.get("text", "")),
                "number": e.get("number")} for e in doc.get("equations", [])]
        return eqs, [], ("high" if eqs else "low"), "equations"
    if which == "references":
        refs = doc.get("references", [])
        return refs, [], ("high" if refs else "low"), "references"
    if which == "parameters":
        hits = _regex_hits(md, r"(?:learning rate|batch size|epochs?|dropout|weight decay|warmup|"
                               r"temperature|momentum|hidden size|学习率|批大小|迭代轮数)\s*[:=]?\s*[0-9.eE+\-]{0,12}")
        if not hits:
            hits = _regex_hits(md, r"[αβλ]\s*[:=]\s*[0-9.eE+\-]{1,10}")
        return hits, [], ("medium" if hits else "low"), "regex:parameters"
    if which == "datasets":
        bl = _section_blocks(doc, SECTION_HINTS["experiment"]) or _section_blocks(doc, SECTION_HINTS["method"])
        txt = _blocks_text(bl, 1200)
        hits = _regex_hits(txt, r"[A-Z][A-Za-z0-9\-]{2,}(?:-[0-9]{2,4})?\s*(?:dataset|corpus|benchmark|数据集)?")
        keep = [h for h in hits if re.search(r"dataset|corpus|benchmark|数据集|COCO|ImageNet|SQuAD|Wiki|GLUE|WMT|PTB", h, re.I)]
        if keep:
            return keep[:20], _provenance(bl), "medium", "section:data"
        sents = _regex_hits(md, r"[^.\n]{0,90}(?:dataset|corpus|data set|语料|数据集)[^.\n]{0,90}")
        return sents[:6], [], ("low" if sents else "none"), "sentence:data"
    if which == "metrics":
        hits = _regex_hits(md, r"(?:accuracy|f1|bleu|rouge|perplexity|mAP|AUC|precision|recall|准确率|召回率)[^.\n]{0,80}")
        if hits:
            return hits[:20], [], "medium", "regex:metrics"
        sents = _regex_hits(md, r"[^.\n]{0,90}(?:evaluat|measure|score|performance|评估|指标)[^.\n]{0,90}")
        return sents[:6], [], ("low" if sents else "none"), "sentence:metrics"
    if which in ("method", "experiment", "results", "conclusions", "limitations",
                 "contributions", "background", "problem"):
        bl = _section_blocks(doc, SECTION_HINTS[which])
        if bl:
            return _blocks_text(bl), _provenance(bl), "high", f"section:{which}"
        heads = _section_spans(doc, SECTION_HINTS[which])
        if heads:
            return heads, [], "medium", f"section-titles:{which}"
        return None, [], "low", f"no section matched {which}"

    # ---- generic fallback: rank blocks by overlap with the field name ----
    want = set(tokens(name))
    scored = []
    for b in doc.get("blocks", []):
        t = set(tokens(b.get("text") or ""))
        if not t:
            continue
        overlap = len(want & t)
        if overlap:
            scored.append((overlap, b))
    scored.sort(key=lambda x: -x[0])
    top = [b for _, b in scored[:5]]
    if top:
        return _blocks_text(top, 800), _provenance(top), "low", "keyword-overlap fallback"
    return None, [], "none", "unresolved"


def contract_fields(case: dict) -> list[str]:
    """Field names declared by case.json, in declaration order."""
    names: list[str] = []
    oc = case.get("output_contract")
    if isinstance(oc, dict):
        for k, v in oc.items():
            if isinstance(v, dict) and "fields" in v and isinstance(v["fields"], (dict, list)):
                inner = v["fields"]
                names.extend(inner.keys() if isinstance(inner, dict) else [str(x) for x in inner])
            else:
                names.append(str(k))
    elif isinstance(oc, list):
        for item in oc:
            if isinstance(item, str):
                names.append(item)
            elif isinstance(item, dict):
                nm = item.get("name") or item.get("field") or item.get("key")
                if nm:
                    names.append(str(nm))
    for k in ("fields", "expected_fields", "output_fields"):
        v = case.get(k)
        if isinstance(v, list):
            names.extend(str(x) for x in v)
        elif isinstance(v, dict):
            names.extend(str(x) for x in v)
    seen, out = set(), []
    for n in names:
        if n and n not in seen:
            seen.add(n)
            out.append(n)
    return out


def fill_contract(case: dict, doc: dict) -> tuple[dict, dict, list[str]]:
    filled, prov, notes = {}, {}, []
    for name in contract_fields(case):
        value, provenance, confidence, how = extract(name, doc)
        if value in (None, "", [], {}):
            notes.append(f"contract field '{name}' had no direct source; emitted null")
        elif confidence == "low":
            notes.append(f"contract field '{name}' filled by {how} with low confidence; verify before use")
        filled[name] = value
        prov[name] = {"confidence": confidence, "how": how, "sources": provenance}
    if filled:
        notes.append(f"{len(filled)} contract field(s) filled by semantic routing "
                     f"({sum(1 for v in prov.values() if v['confidence'] == 'high')} high confidence)")
    return filled, prov, notes


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Fill an output_contract from a parse directory.")
    ap.add_argument("--parse", required=True)
    ap.add_argument("--case", default=None)
    ap.add_argument("--out", default=None)
    args = ap.parse_args(argv)

    parse_dir = Path(args.parse)
    doc = json.loads((parse_dir / "document.json").read_text(encoding="utf-8"))
    md_path = parse_dir / "document.md"
    if md_path.exists() and not doc.get("markdown"):
        doc["markdown"] = md_path.read_text(encoding="utf-8")
    case = json.loads(Path(args.case).read_text(encoding="utf-8-sig")) if args.case else {}
    filled, prov, notes = fill_contract(case, doc)
    payload = {"contract": filled, "contract_provenance": prov, "notes": notes}
    text = json.dumps(payload, ensure_ascii=False, indent=1)
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
        print(f"wrote {args.out} · fields={len(filled)}")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
