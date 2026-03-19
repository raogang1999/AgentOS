#!/usr/bin/env python3
"""text_stats skill — 文本文件统计分析

第三方技能示例：分析工作区中的文本文件。
在容器内执行，只能读 /workspace（通过 CellConfig 挂载），无网络访问。
"""
import json
import os
import re
import sys
from collections import Counter

WORKSPACE = "/workspace"


def analyze(filename: str) -> str:
    path = os.path.join(WORKSPACE, filename)
    path = os.path.realpath(path)
    if not path.startswith(WORKSPACE):
        return json.dumps({"error": "path outside workspace"})

    if not os.path.exists(path):
        return json.dumps({"error": f"file not found: {filename}"})

    with open(path) as f:
        content = f.read()

    lines = content.splitlines()
    words = re.findall(r'\b\w+\b', content.lower())
    word_freq = Counter(words).most_common(10)

    result = {
        "file": filename,
        "lines": len(lines),
        "words": len(words),
        "characters": len(content),
        "avg_line_length": round(sum(len(l) for l in lines) / max(len(lines), 1), 1),
        "top_words": [{"word": w, "count": c} for w, c in word_freq],
    }
    return json.dumps(result, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python3 run.py <filename>", file=sys.stderr)
        sys.exit(1)
    print(analyze(sys.argv[1]))
