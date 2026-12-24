"""Does a web page have text that is worth keeping? Some sites answer "OK" for an error page, a login wall or an empty frame.
The rules are strict on purpose: a short page with real sentences stays, and also a page that is a list of links."""
import re
from urllib.parse import urlsplit

FEWEST = 25  # words, with the words of links
SHORT = 200  # an error page is short; an article about error 404 is not
ERROR = re.compile(r"""^\W*(?:error\W*)?(?:404|410)\W*(?:$|error|page|not\b|[-|:–—])|^\W*not\ found\b|^\W*(?:access\ denied|just\ a\ moment|attention\ required)\W*(?:$|\|)
                       |\b(?:page|site|content|course|link)\s+(?:not\ found|archived|unavailable|no\ longer\ (?:available|exists))\b""", re.I | re.X)
VIDEO = re.compile(r"(?:^|\.)(?:youtube\.com|youtu\.be|youtube-nocookie\.com)$")
WORD = re.compile(r"[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]|\w{2,}")  # Chinese, Japanese and Korean have no spaces, so each sign counts


def video(url: str) -> str | None:
    return "YouTube pages have no transcript here, and brain cannot read captions yet" if VIDEO.search((urlsplit(url).hostname or "").lower()) else None


def problem(title: str | None, body: str) -> str | None:
    """`body` is Markdown. Addresses and pictures are not words."""
    text = re.sub(r"\[([^\[\]]*)\]\([^)]*\)", r"\1", re.sub(r"(?:!\[|\[image:)[^\[\]]*\]\([^)]*\)", "", body))
    words = len(WORD.findall(text))
    if words < SHORT and ERROR.search(title or ""):
        return "The page is an error page, but the site did not report an error"
    return "The page has almost no text. If it matters, save it from a browser and ingest the file." if words < FEWEST else None
