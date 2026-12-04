#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Retrieval quality diagnostic — MCP facade (stdio).

Exposes the read-only RAG retrieval-quality diagnostic as an MCP tool.
The diagnostic kernel stays pure-stdlib; only this facade needs mcp>=1.0.

Run:
    pip install mcp
    python mcp_server.py          # stdio transport
"""
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "retrieval_quality_diag.py")

from mcp.server.fastmcp import FastMCP

mcp = FastMCP("retrieval-quality-diagnostic")


@mcp.tool()
def run_diagnostic(folder: str, golden: str = "") -> dict:
    """RAG 检索质量体检（只读）。

    对给定文档目录做只读检索质量体检；golden 为可选的金标问答集
    JSON 文件路径。返回 JSON 报告（summary、findings、facts），
    报告不含任何文档原文，可安全外发。
    """
    if not os.path.isdir(folder):
        return {"ok": False, "error": f"folder not found: {folder}"}
    cmd = [sys.executable, SCRIPT, folder, "--output"]
    with tempfile.TemporaryDirectory(prefix="rq_mcp_") as tmp:
        cmd.append(tmp)
        if golden:
            if not os.path.isfile(golden):
                return {"ok": False, "error": f"golden file not found: {golden}"}
            cmd += ["--golden", golden]
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=900)
        except subprocess.TimeoutExpired:
            return {"ok": False, "error": "diagnostic timed out (900s)"}
        reports = sorted(f for f in os.listdir(tmp) if f.endswith(".json"))
        if not reports:
            return {"ok": False, "error": "no report produced",
                    "stdout_tail": proc.stdout[-500:],
                    "stderr_tail": proc.stderr[-500:]}
        with open(os.path.join(tmp, reports[0]), encoding="utf-8") as f:
            report = json.load(f)
    return {"ok": True, "report": report}


if __name__ == "__main__":
    mcp.run()
