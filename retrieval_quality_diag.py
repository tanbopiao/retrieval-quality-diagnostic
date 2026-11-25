#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Retrieval Quality Diagnostic — measure how well a document library answers
real questions, locally and read-only.

Ingests a folder of documents, runs built-in coverage probes (common business
topics) and an optional golden Q&A set, and reports hit@1 / hit@3 / MRR,
per-question results, coverage gaps and fix advice. The report contains NO
document text — only filenames, scores, statistics and recommendations.

Usage:
    python retrieval_quality_diag.py <docs_folder> [--golden golden.json]
                                    [--output DIR] [--compare OLD.json]
"""
import argparse
import datetime
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from retrieval_quality_diag import chunking, versions
from retrieval_quality_diag.retrieval import BM25Index

TOOL_VERSION = "1.0.0"
SCHEMA_VERSION = 2

# ---------------------------------------------------------------------------
# Built-in coverage probes: common business topics. Each probe is a
# (topic label, list of query phrasings). A topic is "covered" when at least
# one phrasing retrieves a chunk scoring above COVERAGE_MIN_SCORE.
# ---------------------------------------------------------------------------
COVERAGE_PROBES = [
    ("Orders / order status", [
        "order status where is my order",
        "how to check order progress",
        "order confirmation and tracking",
    ]),
    ("Refunds / returns", [
        "how to get a refund",
        "return policy and procedure",
        "money back guarantee conditions",
    ]),
    ("Shipping / delivery", [
        "shipping options and delivery time",
        "when will my package arrive",
        "delivery cost and carriers",
    ]),
    ("Account management", [
        "create or update my account",
        "password reset and account recovery",
        "close or delete account",
    ]),
    ("Billing / payments", [
        "payment methods accepted",
        "invoice and billing questions",
        "charge appears wrong on card",
    ]),
    ("Compliance / policy", [
        "company policy compliance requirements",
        "regulatory rules we must follow",
        "approval and audit requirements",
    ]),
    ("Onboarding / setup", [
        "getting started setup guide",
        "first time user onboarding steps",
        "installation and configuration",
    ]),
    ("Support / escalation", [
        "how to contact support",
        "escalate a problem to a manager",
        "service level response time",
    ]),
    ("Data / privacy", [
        "how is my personal data used",
        "data retention and deletion",
        "privacy policy and consent",
    ]),
    ("Security / access", [
        "access control and permissions",
        "who can approve access requests",
        "security incident reporting",
    ]),
]

COVERAGE_MIN_SCORE = 1.0   # BM25 score below this counts as "no hit"
GOLDEN_TOP_K = 10          # ranking depth for MRR / hit@3 evaluation

# Stable finding ID -> self-fix effort baseline (person-hours, rough).
# IDs with a <suffix> part look up by the base ID before the colon.
SELF_FIX_HOURS = {
    "RQ-COVERAGE-GAP": 4,        # write/structure content for one missing topic
    "RQ-GOLDEN-MISS": 2,         # fix content or wording for one failed question
    "RQ-LOW-PRECISION": 1.5,     # tune wording/sections so the right doc ranks first
    "RQ-NO-GOLDEN": 2,           # build a first golden Q&A set
    "RQ-EMPTY-INDEX": 0,
}


def _fix_hours(fid):
    base = fid.split(":", 1)[0]
    return SELF_FIX_HOURS.get(base, 0)


def _slug(s):
    return re.sub(r"[^A-Za-z0-9]+", "-", str(s)).strip("-").upper()


SEV_RANK = {"high": 0, "medium": 1, "low": 2, "info": 3}


def _finding(fid, severity, title, detail, advice):
    return {"id": fid, "severity": severity, "title": title,
            "detail": detail, "advice": advice,
            "self_fix_hours": _fix_hours(fid)}


# ---------------------------------------------------------------------------
# Ingestion (in-memory; no manifest written — the tool is read-only)
# ---------------------------------------------------------------------------

def ingest_folder(folder):
    """Read every supported document, build chunks, index them.
    Returns (docs, index, errors). PDF/DOCX without optional deps are
    skipped with a hint, not a failure."""
    docs = {}          # doc_id -> meta
    index = BM25Index()
    errors = []
    if not os.path.isdir(folder):
        return docs, index, [{"file": folder, "error": "folder not found"}]
    for name in sorted(os.listdir(folder)):
        path = os.path.join(folder, name)
        if not os.path.isfile(path):
            continue
        doc_id = name
        chunks, err = chunking.build_chunks(path, doc_id)
        if err or not chunks:
            errors.append({"file": name, "error": err or "no readable text"})
            continue
        text, _ = chunking.read_document(path)
        meta = {
            "path": os.path.abspath(path),
            "family": versions.doc_family(name),
            "version": versions.extract_version(text or "", name),
        }
        docs[doc_id] = meta
        for c in chunks:
            c["family"] = meta["family"]
            c["version"] = meta["version"]
        index.add_chunks(chunks)
        meta["chunks"] = len(chunks)
    return docs, index, errors


# ---------------------------------------------------------------------------
# Golden set evaluation
# ---------------------------------------------------------------------------

def _load_golden(path):
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, list):
        raise ValueError("golden set must be a JSON array")
    items = []
    for i, q in enumerate(data):
        if not isinstance(q, dict) or "question" not in q:
            continue
        items.append({
            "question": q["question"],
            "must_hit_doc": q.get("must_hit_doc"),
            "keywords": q.get("keywords"),
        })
    return items


def _q_matches(hit, item):
    """Does one retrieved chunk satisfy the golden item?"""
    if item.get("must_hit_doc"):
        frag = item["must_hit_doc"].lower()
        return frag in hit["doc_id"].lower()
    if item.get("keywords"):
        text = (hit.get("text") or "").lower()
        return all(k.lower() in text for k in item["keywords"])
    return False


def evaluate_golden(items, index, version_boost):
    results = []
    for item in items:
        hits = index.search(item["question"], top_k=GOLDEN_TOP_K,
                            version_boost=version_boost)
        rank1 = _q_matches(hits[0], item) if hits else False
        rank3 = any(_q_matches(h, item) for h in hits[:3])
        mrr_rank = None
        for pos, h in enumerate(hits, start=1):
            if _q_matches(h, item):
                mrr_rank = pos
                break
        results.append({
            "question": item["question"],
            "hit_at_1": rank1,
            "hit_at_3": rank3,
            "first_match_rank": mrr_rank,
            "top_document": hits[0]["doc_id"] if hits else None,
            "top_score": hits[0]["score"] if hits else 0.0,
        })
    n = len(results) or 1
    metrics = {
        "questions": len(results),
        "hit_at_1": round(sum(1 for r in results if r["hit_at_1"]) / n, 3),
        "hit_at_3": round(sum(1 for r in results if r["hit_at_3"]) / n, 3),
        "mrr": round(sum(1.0 / r["first_match_rank"]
                         for r in results if r["first_match_rank"]) / n, 3),
    }
    return results, metrics


# ---------------------------------------------------------------------------
# Checks
# ---------------------------------------------------------------------------

def check_empty_index(docs, index):
    if not docs or not index.chunks:
        return [_finding(
            "RQ-EMPTY-INDEX", "high",
            "No documents were ingested — nothing to evaluate",
            "The folder produced 0 readable documents.",
            "Check the folder path and file types (.txt/.md/.csv/.json/.log; "
            ".pdf/.docx need pip install pypdf / python-docx).")]
    return []


def check_coverage(index, version_boost):
    findings, probes = [], []
    for topic, queries in COVERAGE_PROBES:
        best_score, best_doc = 0.0, None
        for q in queries:
            for c in index.search(q, top_k=3, version_boost=version_boost):
                if c["score"] > best_score:
                    best_score, best_doc = c["score"], c["doc_id"]
        probes.append({"topic": topic, "best_score": round(best_score, 2),
                       "best_document": best_doc})
        if best_score < COVERAGE_MIN_SCORE:
            sev = "high" if best_score < COVERAGE_MIN_SCORE / 2 else "medium"
            findings.append(_finding(
                f"RQ-COVERAGE-GAP:{_slug(topic)}", sev,
                f"Coverage gap: '{topic}'",
                f"Best retrieval score {best_score:.2f} (threshold {COVERAGE_MIN_SCORE})"
                + (f", best document: {best_doc}" if best_doc else ", no hit at all"),
                "No strong match for this common business topic. Either the "
                "content does not exist in the library, or it is written in "
                "terms too different from everyday language. Users asking "
                "about this topic will not find an answer."))
    return findings, probes


def check_golden(results, metrics):
    findings = []
    for r in results:
        slug = _slug(r["question"])
        if not r["hit_at_3"]:
            findings.append(_finding(
                f"RQ-GOLDEN-MISS:{slug}", "high",
                f"Golden question missed: \"{r['question'][:60]}\"",
                f"No matching document in top 3 (top hit: {r['top_document']}, "
                f"score {r['top_score']:.2f})",
                "Users asking this question get no useful answer. Check "
                "whether the content exists, then align its wording with "
                "how users actually ask."))
        elif not r["hit_at_1"]:
            findings.append(_finding(
                f"RQ-LOW-PRECISION:{slug}", "medium",
                f"Right answer not ranked first: \"{r['question'][:60]}\"",
                f"Match found at rank {r['first_match_rank']} "
                f"(top hit: {r['top_document']}, score {r['top_score']:.2f})",
                "The answer exists but ranks below the top spot. Restructure "
                "sections, sharpen titles, or split mixed-topic documents "
                "so the best match ranks first."))
    return findings


def check_no_golden(golden_path, golden_items):
    if not golden_path:
        return [_finding(
            "RQ-NO-GOLDEN", "medium",
            "No golden Q&A set provided",
            "Coverage probes ran, but there is no task-level quality baseline.",
            "Build a golden set of 20-50 real user questions with the "
            "document (or keywords) that should answer each. Re-run with "
            "--golden to track hit@1 / hit@3 / MRR over time.")]
    return []


# ---------------------------------------------------------------------------
# Report assembly
# ---------------------------------------------------------------------------

def _ver_tuple(v):
    try:
        return tuple(int(p) for p in str(v).split("."))
    except Exception:
        return (0,)


def run_diagnosis(folder, golden_path=None):
    docs, index, errors = ingest_folder(folder)
    boost = {}
    for meta in docs.values():
        t = _ver_tuple(meta["version"])
        if meta["family"] not in boost or t > boost[meta["family"]]:
            boost[meta["family"]] = t

    findings = []
    findings.extend(check_empty_index(docs, index))
    coverage_findings, probes = check_coverage(index, boost)
    findings.extend(coverage_findings)

    golden_items, golden_results, metrics = [], [], None
    if golden_path:
        golden_items = _load_golden(golden_path)
        if golden_items and docs:
            golden_results, metrics = evaluate_golden(golden_items, index, boost)
            findings.extend(check_golden(golden_results, metrics))
    findings.extend(check_no_golden(golden_path, golden_items))

    findings.sort(key=lambda f: (SEV_RANK[f["severity"]], f["id"]))
    summary = {s: sum(1 for f in findings if f["severity"] == s)
               for s in ("high", "medium", "low", "info")}

    report = {
        "report_type": "retrieval_quality_diagnostic",
        "tool_version": TOOL_VERSION,
        "schema_version": SCHEMA_VERSION,
        "generated_at": datetime.datetime.now().isoformat(),
        "folder": os.path.abspath(folder),
        "documents_scanned": len(docs),
        "ingest_errors": errors,
        "coverage_probes": probes,
        "golden_set": {
            "path": os.path.abspath(golden_path) if golden_path else None,
            "questions": len(golden_items),
            "metrics": metrics,
            "results": golden_results,
        },
        "summary": summary,
        "findings": findings,
        "note": ("This report contains no document text — only filenames, "
                 "scores, statistics and recommendations. It is safe to "
                 "share back with us for a quality improvement proposal."),
    }
    return report


def compare_reports(current, old_path):
    """Diff two diagnosis reports by stable finding ID: new/resolved/persisting."""
    with open(old_path, encoding="utf-8") as f:
        old = json.load(f)

    def idmap(rep):
        return {f["id"]: f for f in rep.get("findings", []) if f.get("id")}

    cur, oldm = idmap(current), idmap(old)
    new_ids = sorted(set(cur) - set(oldm))
    resolved_ids = sorted(set(oldm) - set(cur))
    persist_ids = sorted(set(cur) & set(oldm))
    sev_changed = [{"id": i, "from": oldm[i]["severity"], "to": cur[i]["severity"]}
                   for i in persist_ids if oldm[i]["severity"] != cur[i]["severity"]]
    return {
        "compared_against": os.path.abspath(old_path),
        "old_generated_at": old.get("generated_at"),
        "new": [cur[i] for i in new_ids],
        "resolved": [{"id": i, "severity": oldm[i]["severity"], "title": oldm[i]["title"]}
                     for i in resolved_ids],
        "persisting": [cur[i] for i in persist_ids],
        "severity_changed": sev_changed,
    }


def _fmt_metrics(m):
    if not m:
        return "n/a"
    return "hit@1 %.0f%% · hit@3 %.0f%% · MRR %.2f" % (
        m["hit_at_1"] * 100, m["hit_at_3"] * 100, m["mrr"])


def render_md(report):
    lines = [
        "# Retrieval Quality Diagnostic Report",
        "",
        "Generated: %s  |  Folder: `%s`  |  Tool: v%s (schema v%s)" % (
            report["generated_at"], report["folder"],
            report["tool_version"], report["schema_version"]),
        "",
        "Documents scanned: %d  |  Ingest errors: %d" % (
            report["documents_scanned"], len(report["ingest_errors"])),
        "",
        "**Summary:** %d high · %d medium · %d low · %d info" % (
            report["summary"]["high"], report["summary"]["medium"],
            report["summary"]["low"], report["summary"]["info"]),
        "",
        "Golden set: %s (%d questions) — %s" % (
            report["golden_set"]["path"] or "not provided",
            report["golden_set"]["questions"],
            _fmt_metrics(report["golden_set"]["metrics"])),
        "",
        "> %s" % report["note"],
        "",
    ]
    if report["ingest_errors"]:
        lines.append("**Files that could not be read:**")
        for e in report["ingest_errors"]:
            lines.append("- `%s`: %s" % (e["file"], e["error"]))
        lines.append("")
    lines += ["## Findings (by severity)", ""]
    sev_label = {"high": "HIGH", "medium": "MEDIUM", "low": "LOW", "info": "INFO"}
    for f in report["findings"]:
        hours = f.get("self_fix_hours")
        hours_txt = " · self-fix ~%s h" % hours if hours else ""
        lines += ["### [%s] %s" % (sev_label[f["severity"]], f["title"]),
                  "- Finding ID: `%s`%s" % (f["id"], hours_txt),
                  "- %s" % f["detail"],
                  "- **Advice:** %s" % f["advice"], ""]
    lines += ["## Coverage probes", "",
              "| Topic | Best score | Best document |", "|---|---|---|"]
    for p in report["coverage_probes"]:
        lines.append("| %s | %.2f | %s |" % (
            p["topic"], p["best_score"], p["best_document"] or "—"))
    lines.append("")
    if report["golden_set"]["results"]:
        lines += ["## Golden set results", "",
                  "| Question | hit@1 | hit@3 | First match rank | Top document |",
                  "|---|---|---|---|---|"]
        for r in report["golden_set"]["results"]:
            lines.append("| %s | %s | %s | %s | %s |" % (
                r["question"][:50], "Y" if r["hit_at_1"] else "n",
                "Y" if r["hit_at_3"] else "n",
                r["first_match_rank"] or "—",
                r["top_document"] or "—"))
        lines.append("")
    cmp_ = report.get("compare")
    if cmp_:
        lines += ["## Comparison with previous report", "",
                  "- Baseline: `%s` (generated %s)" % (
                      cmp_["compared_against"], cmp_.get("old_generated_at") or "unknown"), ""]
        if cmp_["resolved"]:
            lines.append("**Resolved:**")
            for r in cmp_["resolved"]:
                lines.append("- RESOLVED `%s` %s" % (r["id"], r["title"]))
            lines.append("")
        if cmp_["new"]:
            lines.append("**New:**")
            for n in cmp_["new"]:
                lines.append("- NEW `%s` %s" % (n["id"], n["title"]))
            lines.append("")
        if cmp_["severity_changed"]:
            lines.append("**Severity changed:**")
            for s in cmp_["severity_changed"]:
                lines.append("- CHANGED `%s`: %s -> %s" % (s["id"], s["from"], s["to"]))
            lines.append("")
        if cmp_["persisting"]:
            lines.append("**Persisting** (not yet fixed, follow the advice):")
            for p in cmp_["persisting"]:
                lines.append("- `%s` %s" % (p["id"], p["title"]))
            lines.append("")
        if not (cmp_["resolved"] or cmp_["new"] or cmp_["severity_changed"] or cmp_["persisting"]):
            lines.append("No changes between the two runs.", "")
    lines += ["## Next steps", "",
              "1. Fix high-severity items first: coverage gaps and missed golden questions.",
              "2. Re-run with `--compare previous-report.json` and drive high N → 0.",
              "3. Grow the golden set with real user questions; track hit@1 / hit@3 / MRR over time.",
              "4. Send this report (no document text inside) back to us for a quality improvement proposal.", ""]
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser(
        description="Retrieval quality diagnostic (read-only)")
    ap.add_argument("folder", help="Folder containing your documents")
    ap.add_argument("--golden", default=None,
                    help="Golden Q&A set (JSON array: question + must_hit_doc or keywords)")
    ap.add_argument("--output", default="rq_diag_reports",
                    help="Directory for reports (default: ./rq_diag_reports)")
    ap.add_argument("--compare", metavar="OLD_REPORT.json",
                    help="Compare with a previous JSON report (new/resolved/persisting)")
    args = ap.parse_args()

    report = run_diagnosis(args.folder, golden_path=args.golden)
    if args.compare:
        if not os.path.exists(args.compare):
            print("Compare failed: old report not found: %s" % args.compare)
            sys.exit(2)
        try:
            report["compare"] = compare_reports(report, args.compare)
        except Exception as e:
            print("Compare failed: old report unreadable (%s)" % type(e).__name__)
            sys.exit(2)

    os.makedirs(args.output, exist_ok=True)
    json_path = os.path.join(args.output, "retrieval_quality_report.json")
    md_path = os.path.join(args.output, "retrieval_quality_report.md")
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, ensure_ascii=False)
    with open(md_path, "w", encoding="utf-8") as f:
        f.write(render_md(report))

    s = report["summary"]
    print("Retrieval quality diagnosis complete: %d document(s), %d finding(s) "
          "[high %d / medium %d / low %d / info %d]" % (
              report["documents_scanned"], s["total"] if "total" in s else
              s["high"] + s["medium"] + s["low"] + s["info"],
              s["high"], s["medium"], s["low"], s["info"]))
    gs = report["golden_set"]
    if gs["questions"]:
        print("Golden set: %s" % _fmt_metrics(gs["metrics"]))
    cmp_ = report.get("compare")
    if cmp_:
        print("Compare: %d new | %d resolved | %d persisting" % (
            len(cmp_["new"]), len(cmp_["resolved"]), len(cmp_["persisting"])))
    print("Report written to:")
    print("  %s" % os.path.abspath(json_path))
    print("  %s" % os.path.abspath(md_path))
    print("Safe to share: the report contains no document text.")


if __name__ == "__main__":
    main()
