#!/usr/bin/env python3
"""方法与实验章节写作 Skill 入口。

Phases:
  1) extract  -> 读取材料（config.json / run.txt / train.py 等）写出待写模板
  2) finalize -> 校验方法步骤/环境/参数/数据集/基线/指标/结果/重复/统计/局限/可复现
LLM 在两步之间填充 work/draft.json。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True

CONTRACT = ["method_steps", "environment", "parameters", "datasets", "baselines",
            "metrics", "results", "repetitions", "statistics", "limitations", "reproducibility"]
NUM_RE = re.compile(r"-?\d+(?:[.,]\d+)*(?:[eE][+-]?\d+)?")


def _load(p: Path):
    try:
        return json.loads(p.read_text(encoding="utf-8-sig"))
    except Exception:
        return None


def _resolve_work(work):
    for c in ([Path(work)] if work else []) + [Path("/app/work"), Path(tempfile.gettempdir()) / "method-work"]:
        try:
            c.mkdir(parents=True, exist_ok=True)
            return c
        except (PermissionError, OSError):
            continue
    return Path(tempfile.gettempdir()) / "method-work"


def _material(inp: Path) -> list[dict]:
    out = []
    for p in sorted(inp.iterdir()):
        if p.name.startswith("case") or p.suffix not in (".md", ".txt", ".json", ".py"):
            continue
        try:
            raw = p.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if p.suffix == ".json":
            d = _load(p)
            raw = json.dumps(d, ensure_ascii=False) if d is not None else raw
        text = re.sub(r"\s+", " ", raw).strip()
        if len(text) >= 15:
            out.append({"id": p.stem, "text": text[:4000]})
    return out


def _extract(inp: Path, work: Path, case: dict) -> dict:
    mat = _material(inp)
    tpl = {"_material": mat, **{k: "" for k in CONTRACT}}
    (work / "material.json").write_text(json.dumps(mat, ensure_ascii=False), encoding="utf-8")
    (work / "draft.json").write_text(json.dumps(tpl, ensure_ascii=False, indent=1), encoding="utf-8")
    (work / "case.json").write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")
    return {
        "case_id": case.get("case_id", "unknown"), "status": "partial",
        "task": case.get("task", ""), **{k: "" for k in CONTRACT},
        "sources": [{"id": m["id"], "text": m["text"][:160]} for m in mat],
        "uncertainty": [] if mat else ["no material found"],
        "missing_information": [] if mat else ["no material"],
        "runtime_seconds": 0.0,
    }


def _verify(work: Path) -> dict:
    draft = _load(work / "draft.json") or {}
    issues, checklist = [], []
    for k in CONTRACT:
        v = draft.get(k)
        if v in (None, "", []):
            issues.append(f"missing required field: {k}")
    # 数字必须能在材料中找到来源（可复现性）
    mat_text = " ".join(m["text"] for m in draft.get("_material", []))
    mat_nums = set(NUM_RE.findall(mat_text))
    body = json.dumps({k: draft.get(k) for k in CONTRACT}, ensure_ascii=False)
    for n in NUM_RE.findall(body):
        if n not in mat_nums and re.search(r"\d", n):
            checklist.append(f"number {n} not found in material — verify it is not fabricated")
    return {"issues": issues, "checklist": checklist, "draft": draft}


def compose(case: dict, work: Path, report: dict) -> dict:
    draft = report["draft"]
    issues = report["issues"]
    status = "success" if not issues else "partial"
    result = {
        "case_id": case.get("case_id", "unknown"), "status": status,
        "task": case.get("task", ""),
        **{k: draft.get(k, "") for k in CONTRACT},
        "sources": [{"id": m["id"], "text": m["text"][:160]} for m in draft.get("_material", [])],
        "uncertainty": issues + report["checklist"],
        "missing_information": issues,
        "validation_errors": [],
    }
    return result


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input")
    ap.add_argument("--output", default="/app/output")
    ap.add_argument("--work", default=None)
    ap.add_argument("--finalize", action="store_true")
    a = ap.parse_args(argv)
    inp, out, work = Path(a.input), Path(a.output), _resolve_work(a.work)
    case = _load(inp / "case.json") or {}
    if a.finalize:
        report = _verify(work)
        result = compose(case, work, report)
    else:
        result = _extract(inp, work, case)
    out.mkdir(parents=True, exist_ok=True)
    (out / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"status={result.get('status')} "
          f"next={'done' if a.finalize else 'fill work/draft.json, then --finalize'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
