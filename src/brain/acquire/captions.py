"""Captions of a video from a WebVTT or SRT file that the user has. The text gets one heading for each 60 to 90 seconds, `## t=142s`, so a quote names
its time in the same way as the page of a PDF. The words of a caption are data: they cannot become a heading or a code block."""
import re

from .fetch import Refused

SHORTEST, LONGEST = 60, 90  # seconds of one window
TIME = r"(?:(\d{1,2}):)?([0-5]?\d):([0-5]\d)[.,](\d{1,3})"
CUE = re.compile(rf"\s*{TIME}\s*-->\s*{TIME}(?:\s.*)?", re.A)
BAD = re.compile(r"\s*[-\d][^\s:.,]*[:.,]\S*\s*-->", re.A)
TAG = re.compile(r"</?(?:c|i|b|u|v|s|ruby|rt|lang|font)(?:[.\s][^<>\n]{0,300})?>|<\d[\d:.]{4,12}>|\{\\an?\d{1,2}\}", re.I)
SIGNS = {"&lt;": "<", "&gt;": ">", "&nbsp;": " ", "&lrm;": "", "&rlm;": "", "&amp;": "&"}
BLOCK = re.compile(r"[#>`~=+*|-]|\d{1,9}[.)]\s")  # at the start of a line, Markdown acts on it
END = re.compile(r"[.?!…。？！][\"”’)\]]*$")
ROLL = 8  # lines of a caption that can come from the one before


def convert_captions(data: bytes) -> dict:
    try:
        text = data.decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")
    except UnicodeDecodeError:
        raise Refused("unsupported", "The file is not UTF-8 text")
    spoken = _once(sorted(_cues(text), key=lambda cue: cue[0]))
    if not spoken:
        raise Refused("unsupported", "The file has no caption with a time and words")
    return {"body": "\n\n".join(f"## t={int(start)}s\n\n{_line(words)}" for start, words in _windows(spoken)) + "\n"}


def _cues(text: str) -> list[tuple[float, float, list[str]]]:
    """(start, end, lines). A time that cannot be read refuses the file: its words would get the time of another caption."""
    web, found, lines, before = text.startswith("WEBVTT"), [], None, ""
    for number, line in enumerate(text.split("\n"), 1):
        if m := CUE.fullmatch(line):
            if lines and lines[-1] is before and re.fullmatch(r"\s*\d+\s*", before):
                lines.pop()  # the number of this caption, without an empty line before it
            lines = []
            found.append((_seconds(m.groups()[:4]), _seconds(m.groups()[4:]), lines))
        elif not line or not web and not line.strip():
            lines = None if web else lines  # in WebVTT an empty line ends the caption; an SRT caption can have one inside
        elif BAD.match(line):
            raise Refused("unsupported", f"Line {number} has a time that cannot be read")
        elif lines is not None:
            lines.append(line)
        before = line
    return found


def _seconds(parts) -> float:
    hours, minutes, seconds, rest = parts
    return int(hours or 0) * 3600 + int(minutes) * 60 + int(seconds) + int(rest.ljust(3, "0")) / 1000


def _once(cues: list) -> list[tuple[float, str]]:
    """Automatic captions roll: each one starts with the last lines of the one before. The same words after a pause were really said again."""
    out, last, until = [], [], None
    for start, end, lines in cues:
        lines = [w for line in lines if (w := _words(line))]
        same = 0
        if until is not None and start <= until + 0.1:
            same = next((n for n in range(min(len(last), len(lines), ROLL), 0, -1) if last[-n:] == lines[:n]), 0)
        if lines[same:]:
            out.append((start, " ".join(lines[same:])))
        if lines:
            last, until = lines, max(start, end)
    return out


def _words(line: str) -> str:
    line = re.sub("|".join(SIGNS), lambda m: SIGNS[m.group()], TAG.sub("", line))
    return " ".join(line.split()).replace("<", "&lt;")  # words such as <script> are what somebody said, not a part of the page


def _windows(spoken: list[tuple[float, str]]) -> list[tuple[float, str]]:
    out, first, words = [], spoken[0][0], []
    for i, (start, text) in enumerate(spoken):
        after = spoken[i + 1][0] if i + 1 < len(spoken) else start
        if words and start - first >= SHORTEST and (END.search(words[-1]) or max(start, after) - first > LONGEST):
            out.append((first, " ".join(words)))
            first, words = start, []
        words.append(text)
    return [*out, (first, " ".join(words))]


def _line(words: str) -> str:
    return "\\" + words if BLOCK.match(words) else words
