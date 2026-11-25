#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Tests for retrieval_quality_diag.py — run against the sample SOP library.

Usage: python test_rq_diag.py
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
TOOL = os.path.join(HERE, "retrieval_quality_diag.py")
SAMPLES = os.path.join(HERE, "..", "sop-retrieval-mcp", "sample_sops")

PASS = []


def check(name, cond, detail=""):
    if cond:
        PASS.append(name)
        print("  PASS %s" % name)
    else:
        print("  FAIL %s %s" % (name, detail))
        sys.exit(1)


def run(args):
    r = subprocess.run([sys.executable, TOOL] + args,
                       capture_output=True, text=True)
    if r.returncode != 0:
        print(r.stdout)
        print(r.stderr)
        sys.exit(1)
    return r.stdout


def main():
    work = tempfile.mkdtemp(prefix="rqd_test_")
    samples = os.path.abspath(SAMPLES)

    # --- run 1: no golden set ---
    print("[1] run without golden set")
    out = run([samples, "--output", os.path.join(work, "r1")])
    check("run1 completes", "Retrieval quality diagnosis complete" in out)
    r1 = json.load(open(os.path.join(work, "r1", "retrieval_quality_report.json")))
    check("run1 scanned 6 docs", r1["documents_scanned"] == 6,
          str(r1["documents_scanned"]))
    ids1 = [f["id"] for f in r1["findings"]]
    check("run1 has RQ-NO-GOLDEN", "RQ-NO-GOLDEN" in ids1)
    check("run1 no RQ-EMPTY-INDEX", "RQ-EMPTY-INDEX" not in ids1)
    check("run1 all findings have self_fix_hours",
          all("self_fix_hours" in f for f in r1["findings"]))
    check("run1 coverage probes ran", len(r1["coverage_probes"]) == 10)
    check("run1 no doc text leaked (spot check)",
          all("warehouse" not in json.dumps(f) for f in r1["findings"]))

    # --- golden set: 1 hit + 1 miss ---
    print("[2] run with golden set (1 hit, 1 miss)")
    golden = [
        # should hit SOP-WH-005 Dispatch
        {"question": "What must be checked before dispatching goods?",
         "must_hit_doc": "SOP-WH-005"},
        # nonsense question — should miss
        {"question": "quantum flux capacitor recalibration sequence",
         "keywords": ["quantum", "flux", "capacitor"]},
    ]
    golden_path = os.path.join(work, "golden.json")
    json.dump(golden, open(golden_path, "w"))
    out = run([samples, "--golden", golden_path,
               "--output", os.path.join(work, "r2")])
    r2 = json.load(open(os.path.join(work, "r2", "retrieval_quality_report.json")))
    ids2 = [f["id"] for f in r2["findings"]]
    check("run2 RQ-GOLDEN-MISS present",
          any(i.startswith("RQ-GOLDEN-MISS:") for i in ids2), str(ids2))
    check("run2 no RQ-NO-GOLDEN (golden provided)", "RQ-NO-GOLDEN" not in ids2)
    gs = r2["golden_set"]
    check("run2 metrics present", gs["metrics"] is not None)
    check("run2 hit@1 == 0.5", gs["metrics"]["hit_at_1"] == 0.5,
          str(gs["metrics"]))
    check("run2 MRR between 0 and 1", 0 <= gs["metrics"]["mrr"] <= 1)
    check("run2 RQ-NO-GOLDEN gone from ids1 stable",
          "RQ-NO-GOLDEN" in ids1 and "RQ-NO-GOLDEN" not in ids2)

    # --- compare round-trip: r2 vs r1 ---
    print("[3] --compare round-trip")
    out = run([samples, "--golden", golden_path,
               "--output", os.path.join(work, "r3"),
               "--compare", os.path.join(work, "r1", "retrieval_quality_report.json")])
    check("run3 compare summary printed",
          "Compare:" in out and "resolved" in out)
    r3 = json.load(open(os.path.join(work, "r3", "retrieval_quality_report.json")))
    cmp_ = r3["compare"]
    check("compare resolved contains RQ-NO-GOLDEN",
          any(r["id"] == "RQ-NO-GOLDEN" for r in cmp_["resolved"]))
    check("compare new contains GOLDEN-MISS",
          any(n["id"].startswith("RQ-GOLDEN-MISS:") for n in cmp_["new"]))
    check("compare persisting non-empty", len(cmp_["persisting"]) > 0)
    check("compare old_generated_at matches r1",
          cmp_["old_generated_at"] == r1["generated_at"])

    # --- ID stability across runs ---
    print("[4] ID stability")
    out = run([samples, "--golden", golden_path,
               "--output", os.path.join(work, "r4")])
    r4 = json.load(open(os.path.join(work, "r4", "retrieval_quality_report.json")))
    ids4 = [f["id"] for f in r4["findings"]]
    check("IDs identical across identical runs", ids2 == ids4)

    # --- markdown render with compare section ---
    print("[5] markdown render")
    md = open(os.path.join(work, "r3", "retrieval_quality_report.md")).read()
    check("md has compare section", "Comparison with previous report" in md)
    check("md has RESOLVED entry", "RESOLVED `RQ-NO-GOLDEN`" in md)
    check("md has metrics line", "hit@1" in md)

    shutil.rmtree(work, ignore_errors=True)
    print("\nALL %d CHECKS PASSED" % len(PASS))


if __name__ == "__main__":
    main()
