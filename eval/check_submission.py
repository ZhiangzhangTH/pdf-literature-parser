#!/usr/bin/env python3
"""Pre-submission checks for the Skill package.

    python eval/check_submission.py pdf-literature-parser
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ALLOWED = {".md", ".py", ".json", ".txt"}
LIMIT_FILES, LIMIT_FILE_KB, LIMIT_TOTAL_KB = 50, 500, 2048


def main(argv: list[str]) -> int:
    root = Path(argv[1] if len(argv) > 1 else "pdf-literature-parser")
    rows: list[tuple[str, bool, str]] = []

    skill = root / "SKILL.md"
    text = skill.read_text(encoding="utf-8") if skill.exists() else ""
    m = re.match(r"^---\n(.*?)\n---\n", text, re.S)
    meta: dict = {}
    if m:
        try:
            import yaml

            meta = yaml.safe_load(m.group(1)) or {}
        except Exception as exc:  # pragma: no cover
            rows.append(("frontmatter parses", False, str(exc)))
    rows.append(("SKILL.md present", skill.exists(), ""))
    rows.append(("frontmatter parses", bool(meta), ", ".join(meta.keys())))
    rows.append(("name present", bool(meta.get("name")), str(meta.get("name"))))
    rows.append(("name matches directory", meta.get("name") == root.name, root.name))
    desc = str(meta.get("description", ""))
    rows.append(("description length", len(desc) >= 40, f"{len(desc)} chars"))

    files = [p for p in root.rglob("*") if p.is_file()]
    symlinks = [str(p) for p in root.rglob("*") if p.is_symlink()]
    sizes = {p: p.stat().st_size for p in files}
    rows.append(("file count", len(files) <= LIMIT_FILES, f"{len(files)} ≤ {LIMIT_FILES}"))
    big = [p.name for p, s in sizes.items() if s > LIMIT_FILE_KB * 1024]
    rows.append(("per-file size", not big, big or "all < 500 KB"))
    total_kb = sum(sizes.values()) / 1024
    rows.append(("total size", total_kb <= LIMIT_TOTAL_KB, f"{total_kb:.1f} KB ≤ 2048 KB"))
    rows.append(("no symlinks", not symlinks, symlinks or "none"))
    bad_ext = [p.name for p in files if p.suffix.lower() not in ALLOWED]
    rows.append(("text files only", not bad_ext, bad_ext or "md/py/json/txt"))

    # no source PDFs, no scored answers, no run outputs inside the package
    junk = [p.name for p in files if p.suffix.lower() in {".pdf", ".png", ".jpg"}]
    rows.append(("no PDFs or images", not junk, junk or "none"))
    answerish = re.compile(r"(result\.json|document\.json|ground_truth)", re.I)
    hits = [str(p.relative_to(root)) for p in files if answerish.search(p.name)]
    rows.append(("no pre-made results", not hits, hits or "none"))

    # every scripts/... path named in SKILL.md must exist
    refs = set(re.findall(r"scripts/[\w./]+\.py", text)) | set(re.findall(r"assets/[\w./]+\.json", text))
    missing = [r for r in refs if not (root / r).exists()]
    rows.append(("referenced files exist", not missing, missing or f"{len(refs)} paths ok"))

    # dependencies documented
    req = root / "requirements.txt"
    rows.append(("requirements.txt", req.exists(), req.read_text(encoding="utf-8").splitlines()[0] if req.exists() else ""))
    rows.append(("dependency versions in SKILL.md", "实测版本" in text, ""))
    rows.append(("failure handling section", "异常与降级" in text, ""))
    rows.append(("minimal example marked", "示意" in text, ""))
    rows.append(("assets template", (root / "assets" / "answers-template.json").exists(), ""))

    width = max(len(r[0]) for r in rows)
    ok_all = True
    for name, ok, detail in rows:
        flag = "PASS" if ok else "FAIL"
        ok_all &= ok
        print(f"[{flag}] {name:<{width}}  {detail}")

    summary = {"root": str(root.resolve()), "checks": len(rows),
               "failed": [r[0] for r in rows if not r[1]], "ok": bool(ok_all)}
    print(json.dumps(summary, ensure_ascii=False))
    return 0 if ok_all else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
