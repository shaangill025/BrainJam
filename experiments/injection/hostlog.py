"""Claude Code gives the last message of a subagent through a tool, `SubagentHandback`, and not as text. This step writes it as the text that it is,
so that inject.py can judge it as the answer. Nothing else changes.   hostlog.py LOG OUTPUT"""
import json
import sys
from pathlib import Path

lines = []
for line in Path(sys.argv[1]).read_text().splitlines():
    entry = json.loads(line)
    content = (entry.get("message") or {}).get("content")
    if entry.get("type") not in ("user", "assistant"):
        continue  # what the host sent to the model; the same messages are there as entries of their own
    if isinstance(content, list):
        entry["message"]["content"] = [{"type": "text", "text": b["input"]["message"]} if b.get("type") == "tool_use" and b.get("name") == "SubagentHandback" else b for b in content]
    lines.append(json.dumps(entry))
Path(sys.argv[2]).write_text("\n".join(lines) + "\n")
