#!/usr/bin/env python3
"""Strict package scan: everything the sandbox pre-check may reject.

    python eval/check_package.py path/to/skill-dir [--zip out.zip]

Checks, in the order the platform usually applies them:
  1. SKILL.md at root, frontmatter at byte 0 (no BOM), valid YAML, name/description
  2. every file has a whitelisted extension, ASCII filename, no dotfiles
  3. no cache/SCM/example-output directories
  4. text files are UTF-8 (no BOM, no NUL), JSON files parse, Python files compile
  5. size/count limits, no symlinks, no empty directories
"""
from __future__ import annotations

import json
import py_compile
import re
import sys
import tempfile
import zipfile
from pathlib import Path

TEXT_EXT = {".md", ".txt", ".json", ".py", ".yaml"}  # platform static-resource whitelist (subset we use)
BANNED_DIRS = {"__pycache__", ".git", ".github", "node_modules", ".ipynb_checkpoints", "results", "outputs", ".idea", ".vscode"}
BANNED_NAMES = {".DS_Store", "Thumbs.db"}
PLACEHOLDER = re.compile(r"example\.(com|org|net)|github\.com/example|your-org|TODO|localhost|127\.0\.0\.1", re.I)
LIMIT_FILES, LIMIT_FILE_KB, LIMIT_TOTAL_KB = 50, 500, 2048


def scan(root: Path) -> list[tuple[str, bool, str]]:
    rows: list[tuple[str, bool, str]] = []
    files = sorted(p for p in root.rglob("*") if p.is_file())
    dirs = [p for p in root.rglob("*") if p.is_dir()]

    skill = root / "SKILL.md"
    raw = skill.read_bytes() if skill.exists() else b""
    rows.append(("SKILL.md at root", skill.exists(), str(skill)))
    rows.append(("frontmatter at byte 0", raw.startswith(b"---\n"), raw[:8].decode("utf-8", "replace")))
    rows.append(("no BOM", not raw.startswith(b"\xef\xbb\xbf"), ""))

    meta = {}
    m = re.match(rb"^---\n(.*?)\n---\n", raw, re.S)
    if m:
        try:
            import yaml

            meta = yaml.safe_load(m.group(1).decode("utf-8")) or {}
        except Exception as exc:
            rows.append(("frontmatter YAML", False, str(exc)))
    rows.append(("frontmatter YAML", bool(meta), ", ".join(meta)))
    rows.append(("name format", isinstance(meta.get("name"), str) and bool(re.fullmatch(r"[a-z0-9][a-z0-9-]{1,62}", meta.get("name", ""))), str(meta.get("name"))))
    rows.append(("description length", 40 <= len(str(meta.get("description", ""))) <= 1024, f"{len(str(meta.get('description','')))}"))
    rows.append(("name == directory", meta.get("name") == root.name, root.name))
    rows.append(("no tabs in frontmatter", b"\t" not in (m.group(1) if m else b""), ""))
    desc_line = [l for l in (m.group(1).decode("utf-8") if m else "").splitlines() if l.startswith("description:")]
    rows.append(("description is one line", len(desc_line) == 1, f"{len(desc_line)} line(s)"))

    # first fenced block must be the single entry command, absolute path
    body = text if (text := raw.decode("utf-8", "replace")) else ""
    first = re.search(r"```[a-zA-Z]*\n(.*?)```", body, re.S)
    first_cmd = first.group(1).strip() if first else ""
    cmd_lines = [l for l in first_cmd.splitlines() if l.strip() and not l.strip().startswith("#")]
    rows.append(("first block = 1 command", len(cmd_lines) == 1, first_cmd[:80].replace("\n", " ")))
    rows.append(("entry command absolute", bool(cmd_lines) and re.search(r"\s/(?:skills|app|opt)/\S+\.py", cmd_lines[0]) is not None, cmd_lines[0][:80] if cmd_lines else ""))
    entry = root / "scripts" / "main.py"
    rows.append(("scripts/main.py exists", entry.exists(), ""))

    placeholders = []
    for p in files:
        t = p.read_text(encoding="utf-8", errors="ignore")
        hits = sorted({mm.group(0) for mm in PLACEHOLDER.finditer(t)})
        if hits:
            placeholders.append(f"{p.name}:{hits}")
    rows.append(("no placeholder URLs", not placeholders, placeholders or "none"))

    bad_ext = sorted({p.suffix.lower() or "<none>" for p in files} - TEXT_EXT)
    rows.append(("extensions whitelisted", not bad_ext, ", ".join(bad_ext) or "all text"))
    bad_dirs = sorted({d.name for d in dirs if d.name in BANNED_DIRS})
    rows.append(("no cache/results dirs", not bad_dirs, ", ".join(bad_dirs) or "none"))
    dot = [p.name for p in files if p.name.startswith(".")]
    rows.append(("no dotfiles", not dot, dot or "none"))
    rows.append(("ASCII filenames", all(p.name.isascii() for p in files), ""))
    rows.append(("no spaces in names", all(" " not in p.name for p in files), ""))

    bom, nul, badutf = [], [], []
    for p in files:
        data = p.read_bytes()
        if data.startswith(b"\xef\xbb\xbf"):
            bom.append(p.name)
        if b"\x00" in data:
            nul.append(p.name)
        try:
            data.decode("utf-8")
        except UnicodeDecodeError:
            badutf.append(p.name)
    rows.append(("UTF-8 without BOM", not (bom or badutf), bom + badutf or "ok"))
    rows.append(("no NUL bytes", not nul, nul or "none"))

    bad_json = []
    for p in files:
        if p.suffix == ".json":
            try:
                json.loads(p.read_text(encoding="utf-8"))
            except Exception as exc:
                bad_json.append(f"{p.name}: {exc}")
    rows.append(("JSON parses", not bad_json, bad_json or "ok"))

    bad_py = []
    for p in files:
        if p.suffix == ".py":
            try:
                compile(p.read_text(encoding="utf-8"), str(p), "exec")
            except SyntaxError as exc:
                bad_py.append(f"{p.name}: {exc}")
    rows.append(("Python compiles", not bad_py, bad_py or "ok"))

    sizes = {p: p.stat().st_size for p in files}
    rows.append(("file count", len(files) <= LIMIT_FILES, f"{len(files)}"))
    big = [p.name for p, s in sizes.items() if s > LIMIT_FILE_KB * 1024]
    rows.append(("per-file <= 500 KB", not big, big or "ok"))
    total = sum(sizes.values()) / 1024
    rows.append(("total <= 2048 KB", total <= LIMIT_TOTAL_KB, f"{total:.1f} KB"))
    rows.append(("no symlinks", not any(p.is_symlink() for p in root.rglob("*")), ""))
    empty = [str(d.relative_to(root)) for d in dirs if not any(d.iterdir())]
    rows.append(("no empty dirs", not empty, empty or "none"))

    abs_paths = []
    for p in files:
        if p.suffix in {".py", ".md", ".json", ".txt"}:
            t = p.read_text(encoding="utf-8", errors="ignore")
            if re.search(r"[A-Za-z]:\\\\|[A-Za-z]:\\Users|/home/|/Users/", t):
                abs_paths.append(p.name)
    rows.append(("no absolute paths", not abs_paths, abs_paths or "none"))
    return rows


def build_zip(root: Path, out: Path, flat: bool = False) -> None:
    """flat=False keeps a top-level folder; flat=True puts SKILL.md at the root."""
    out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for p in sorted(root.rglob("*")):
            if p.is_file():
                arc = p.relative_to(root) if flat else Path(root.name) / p.relative_to(root)
                z.write(p, arc)


def main(argv: list[str]) -> int:
    root = Path(argv[1] if len(argv) > 1 else "pdf-literature-parser")
    if not root.is_dir():
        print(f"not a directory: {root}")
        return 2
    rows = scan(root)
    w = max(len(r[0]) for r in rows)
    ok = True
    for name, good, detail in rows:
        ok &= good
        print(f"[{'PASS' if good else 'FAIL'}] {name:<{w}}  {detail}")
    if "--zip" in argv:
        out = Path(argv[argv.index("--zip") + 1])
        flat = "--flat" in argv
        build_zip(root, out, flat=flat)
        with zipfile.ZipFile(out) as z:
            names = z.namelist()
        bad = [n for n in names if Path(n).suffix.lower() not in TEXT_EXT or Path(n).is_dir()]
        root_entry = "SKILL.md" if flat else f"{root.name}/SKILL.md"
        print(f"\nzip: {out} · {len(names)} entries · root entry: {root_entry in names} · "
              f"non-whitelisted: {bad or 'none'} · {out.stat().st_size/1024:.1f} KB")
        ok &= not bad and root_entry in names
    print(json.dumps({"root": str(root), "ok": bool(ok), "failed": [r[0] for r in rows if not r[1]]}, ensure_ascii=False))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
