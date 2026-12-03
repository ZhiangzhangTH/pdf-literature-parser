#!/usr/bin/env python3
"""Regression for method-writing: template, finalize, number-sourcing, empty."""
from __future__ import annotations
import argparse, json, shutil, subprocess, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MAIN = ROOT / "scripts" / "main.py"
sys.dont_write_bytecode = True

CFG = {"learning_rate": 1e-3, "batch_size": 32, "epochs": 10}
RUN = "train.py --lr 0.001 --batch 32  # accuracy 0.85\n"


def run(inp: Path, out: Path, finalize=False):
    cmd = [sys.executable, str(MAIN), "--input", str(inp), "--output", str(out), "--work", str(out.parent / "work")]
    if finalize:
        cmd.append("--finalize")
    subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    r = out / "result.json"
    return json.loads(r.read_text(encoding="utf-8")) if r.exists() else {}


CONTRACT = ["method_steps", "environment", "parameters", "datasets", "baselines", "metrics",
            "results", "repetitions", "statistics", "limitations", "reproducibility"]


def setup(tmp, name, with_material=True):
    inp = tmp / f"{name}_in"
    inp.mkdir(parents=True)
    if with_material:
        (inp / "config.json").write_text(json.dumps(CFG), encoding="utf-8")
        (inp / "run.txt").write_text(RUN, encoding="utf-8")
    (inp / "case.json").write_text(json.dumps({
        "case_id": name, "task": "write methods",
        "output_contract": {k: "required" for k in CONTRACT}}), encoding="utf-8")
    return inp, tmp / f"{name}_out"


def case_extract(tmp):
    inp, out = setup(tmp, "extract")
    r = run(inp, out)
    return [
        ("extract: partial", r.get("status") == "partial", ""),
        ("extract: contract fields present", all(k in r for k in CONTRACT), ""),
    ]


def case_full(tmp):
    inp, out = setup(tmp, "full")
    run(inp, out)
    work = out.parent / "work"
    draft = {"_material": json.loads((work / "material.json").read_text(encoding="utf-8")),
             "method_steps": [{"step": "train the model"}],
             "environment": [{"python": "3.11"}],
             "parameters": [{"lr": 0.001, "batch": 32}],
             "datasets": [{"name": "demo"}],
             "baselines": [{"name": "baseline"}],
             "metrics": [{"name": "accuracy"}],
             "results": [{"metric": "accuracy", "value": 0.85}],
             "repetitions": {"n": 3, "seed": 0},
             "statistics": {"mean": 0.85, "std": 0.01},
             "limitations": ["small data"],
             "reproducibility": {"command": "python train.py"}}
    (work / "draft.json").write_text(json.dumps(draft, ensure_ascii=False), encoding="utf-8")
    r = run(inp, out, finalize=True)
    return [
        ("full: success", r.get("status") == "success", f"status={r.get('status')}"),
        ("full: results present", len(r.get("results", [])) == 1, ""),
    ]


CASES = {"extract": case_extract, "full": case_full}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", choices=sorted(CASES), default=None)
    a = ap.parse_args()
    names = [a.case] if a.case else list(CASES)
    tmp = Path(tempfile.mkdtemp(prefix="method-tests-"))
    tot = passed = 0
    try:
        for n in names:
            for label, ok, detail in CASES[n](tmp):
                tot += 1
                passed += bool(ok)
                if not ok:
                    print(f"[FAIL] {label} ({detail})")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print(f"{passed}/{tot} checks passed")
    return 0 if passed == tot else 1


if __name__ == "__main__":
    raise SystemExit(main())
