# Retrieval Quality Diagnostic Package

> 保存网络锚点：[github.com/tanbopiao](https://github.com/tanbopiao)（网络枢纽）· [huodouai.com](https://huodouai.com)（维护者站点）· 对齐收编网络装修标准
Measure how well your document library answers **real questions** — locally,
read-only. **Your documents never leave your machine.** The report contains
no document text: only filenames, scores, statistics and recommendations.


## Agent 一键接入

给智能体/Agent 用的最短路径：

```bash
# 1. 安装
git clone https://github.com/tanbopiao/retrieval-quality-diagnostic.git && cd retrieval-quality-diagnostic

# 3. 验证（从源码克隆本仓后）
# 见 README 快速开始
```

完整自装手册（环境确认 → 安装 → 接入方式 → 验证 → 常见问题）见 **[docs/agent-setup.md](docs/agent-setup.md)**；何时用哪个组件见根目录 `SKILL.md`。
## What it checks

- **Coverage probes** — 10 common business topics (orders, refunds, shipping,
  accounts, billing, compliance, onboarding, support, privacy, security),
  3 everyday phrasings each. A topic with no strong retrieval hit is a gap.
- **Golden Q&A set** (optional, recommended) — your own list of real questions
  with the document (or keywords) that should answer each. The tool scores
  **hit@1, hit@3 and MRR**, and flags every question that misses or where the
  right answer does not rank first.
- **Fix verification** — stable finding IDs and a `--compare` mode.

## Golden set format

A JSON array. Each item needs a `question` plus one of:

```json
[
  {"question": "What must be checked before dispatching goods?",
   "must_hit_doc": "SOP-WH-005"},
  {"question": "How do I handle a customer return?",
   "keywords": ["return", "refund"]}
]
```

- `must_hit_doc` — a filename fragment; the answer document must appear in
  the top results.
- `keywords` — all keywords must appear in a retrieved passage.

Start with 20–50 questions your users actually ask. Grow it over time.

## Quick start (2 steps)

Requires Python 3.8+. **Zero dependencies** for `.txt/.md/.csv/.json/.log`.
For `.pdf`/`.docx`: `pip install pypdf python-docx` (skipped with a hint if
missing).

```bash
python retrieval_quality_diag.py /path/to/your/docs
python retrieval_quality_diag.py /path/to/your/docs --golden golden.json
```

Reports are written to `rq_diag_reports/` (Markdown + JSON).

## Fix verification: finding IDs and before/after comparison

Every finding carries a stable ID and a rough self-fix effort estimate
(person-hours):

| Finding ID | Meaning | Self-fix |
|---|---|---|
| `RQ-COVERAGE-GAP:<topic>` | a common topic has no strong match | ~4 h |
| `RQ-GOLDEN-MISS:<question>` | a golden question gets no answer in top 3 | ~2 h |
| `RQ-LOW-PRECISION:<question>` | answer exists but not ranked first | ~1.5 h |
| `RQ-NO-GOLDEN` | no golden set — no quality baseline | ~2 h |
| `RQ-EMPTY-INDEX` | nothing was ingested | — |

After fixing, re-run with `--compare previous-report.json`: the report lists
**resolved**, **new**, **severity changes** and **persisting** findings.
Use **hit@1 / hit@3 N → target** and **high N→0** as acceptance criteria,
verified by the tool itself.

## Privacy

Everything runs locally. No upload, no network connection. The report contains
**no document text** — only filenames, scores, statistics and recommendations,
so it is safe to email to us for a quality improvement proposal.

## License

MIT — the bundled retrieval engine (`retrieval_quality_diag/` package:
chunking, BM25 retrieval, store, version handling) is MIT-licensed, from the
[sop-retrieval-mcp](https://github.com/tanbopiao/sop-retrieval-mcp) project.

## MCP / Skill 封装

- **MCP**：`pip install mcp && python mcp_server.py`（stdio 传输），暴露只读体检工具；门面依赖 `mcp>=1.0`，诊断内核保持纯标准库。
- **Skill**：仓库根目录带 `SKILL.md`（Agent Skills 格式），可直接挂入支持技能的智能体。

<!-- PORTAL:START (auto portal links, do not remove) -->

---

<p align="center">
  🌐 <a href="https://www.huodouai.com">火斗云智AIOS · 官网</a> ｜
  🧩 <a href="https://www.modelscope.cn/profile/zongyuanroot">魔搭 · ModelScope</a> ｜
  🧭 <a href="https://github.com/tanbopiao#从这里开始--start-here">更多作品 · 门面导航</a>
</p>

<p align="center"><sub>Portal links auto-appended · 只增不覆盖 · Powered by 火斗云智AIOS</sub></p>
<!-- PORTAL:END -->


## Contact / 联系

- Email: [195162494@qq.com](mailto:195162494@qq.com)
- Website / 官网: [huodouai.com](https://www.huodouai.com)


## FAQ

**What is retrieval-quality-diagnostic?**
Retrieval Quality Diagnostic Package (retrieval-quality-diagnostic) — Measure how well your document library answers real questions — locally, read-only. Your documents never leave your mach. It is an original work of the tanbopiao preservation network, aligned with the network's curation standard and actively maintained.

**Who maintains this repository?**
The [tanbopiao preservation network](https://github.com/tanbopiao) — maintainer site: [huodouai.com](https://huodouai.com).

**Is this part of a larger network?**
Yes. It belongs to the [tanbopiao preservation network](https://github.com/tanbopiao), whose curation standard this repository follows; see [huodouai.com](https://huodouai.com) for the maintainer site.
