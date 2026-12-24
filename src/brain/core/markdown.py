"""Line rules for Markdown that several modules use."""
import re

FENCE = re.compile(r"^((?:[ \t>]|[-*+] |\d{1,9}[.)] )*)(`{3,}|~{3,})")
CODE_SPAN = re.compile(r"((?<!`)(`{1,9})(?!`).{1,2000}?(?<!`)\2(?!`))", re.S)  # limits keep hostile text from being slow


def fences(text: str):
    """Yield (line, is_code). Fence lines count as code. A fence in a quote or list ends when the quote or list ends."""
    fence, quoted, indent = None, False, 0
    for line in text.split("\n"):
        m = FENCE.match(line)
        if fence and line.strip() and (quoted and not line.lstrip().startswith(">") or len(line) - len(line.lstrip()) < indent):
            fence = None
        if fence:
            yield line, True
            if m and m.group(2).startswith(fence) and not line[m.end():].strip():
                fence = None
        else:
            if m:
                fence, quoted, indent = m.group(2), ">" in m.group(1), len(line) - len(line.lstrip())
            yield line, bool(m)
