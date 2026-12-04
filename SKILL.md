---
name: retrieval-quality-diagnostic
description: 对文档目录做 RAG 检索质量只读体检，可选金标问答集对照，报告不含文档原文。
---

# 检索质量体检（Retrieval Quality Diagnostic）

当用户要评估一个 RAG 项目的检索质量（分块、召回、金标对照）时使用。folder 为文档目录，golden 为可选金标问答集 JSON。

## 用法

```bash
python3 retrieval_quality_diag.py <folder> [--golden GOLDEN.json]
```

## 输出说明

生成报告目录下的 Markdown 与 JSON 报告；报告不含任何文档原文，可安全外发。
