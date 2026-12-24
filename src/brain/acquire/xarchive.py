"""Reader for the JSON export of xarchive (github.com/sytelus/xarchive, MIT), schema versions 1 and 2. It reads the file only.
No code of xarchive is used here, and this module does not contact X."""
import json
import re
from datetime import UTC, datetime

from ..core.errors import BrainError
from ..core.ids import now

NEWEST = 2


def read_xarchive(export: dict, skip):
    info, posts = export["export_metadata"], export["bookmarks"]
    if not isinstance(info, dict) or not isinstance(posts, list):
        raise BrainError("IMPORT_INVALID", "The xarchive export has a wrong structure")
    found = info.get("schema_version") or 1
    if not isinstance(found, int) or found > NEWEST:
        raise BrainError("FORMAT_UNSUPPORTED", f"The export has xarchive schema {found}; this program knows {NEWEST}", "Update brain")
    coverage = info.get("collection") if isinstance(info.get("collection"), dict) else {}
    state = coverage.get("bookmarks", "unknown")
    notes = [] if state == "complete" else [f"xarchive reports its scan of bookmarks as '{state}', so some can be missing. Run a full refresh there."]
    names = {f["id"]: f["name"] for f in export.get("folders") or [] if isinstance(f, dict) and isinstance(f.get("id"), str) and isinstance(f.get("name"), str)}
    return _records(posts, names, info.get("exported_at") or now(), skip), notes


def _records(posts, names, exported_at, skip):
    for post in posts:
        data = json.dumps(post, ensure_ascii=False, sort_keys=True).encode("utf-8", "replace")
        try:
            yield data, _item(post, names, exported_at, skip)
        except (KeyError, TypeError, AttributeError, ValueError):
            yield data, skip("a field has the wrong type")


def _item(post: dict, names: dict, exported_at, skip):
    number = post["tweet_id"]
    if not re.fullmatch(r"\d{1,25}", number):
        raise ValueError
    text, links = _text(post)
    if not text:
        return skip("the post is not available on X and has no saved text" if post.get("status") == "unavailable" else "the post has no text, link or media")
    who = post.get("author") or {}
    handle = who.get("screen_name") if re.fullmatch(r"\w{1,20}", who.get("screen_name") or "", re.A) else None
    if post.get("in_reply_to_tweet_id"):
        links.append({"url": _address(post["in_reply_to_tweet_id"]), "relation": "replies_to"})
    folders = [{"id": i, "title": names.get(i, i)} for i in post.get("folder_ids") or []] or [{"id": f"legacy:{n}", "title": n} for n in post.get("folders") or []]
    item = {"contract": "SourceItem/1", "origin": "x", "platform_id": number, "url": _address(number, handle or "i"), "kind": "post", "text": text,
            "author": " ".join(x for x in (who.get("name"), handle and f"(@{handle})") if x) or None, "published_at": _date(post.get("created_at")),
            "captured_at": exported_at, "links": links, "collections": folders}
    return {k: v for k, v in item.items() if v is not None}


def _address(number: str, handle: str = "i") -> str:
    return f"https://x.com/{handle}/status/{number}"


def _date(value) -> str | None:
    for form in ("%a %b %d %H:%M:%S %z %Y", "%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%dT%H:%M:%S.%f%z"):
        try:
            return datetime.strptime(value, form).astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        except (ValueError, TypeError):
            pass
    return None


def _plain(text: str | None) -> str:
    """X gives & < > as entities in short posts and as characters in long ones. A tag must stay text in both."""
    return re.sub(r"<(?=[A-Za-z/!])", "&lt;", (text or "").replace("&amp;", "&")).strip()


def _label(text: str | None) -> str:
    return " ".join(re.sub(r"[\[\]]", "", _plain(text)).split())


def _text(post: dict) -> tuple[str, list[dict]]:
    """Counts of likes and views are left out on purpose. They change each day and would make false revisions."""
    text, links = _plain(post.get("full_text")), []
    for u in (post.get("entities") or {}).get("urls") or []:
        if u.get("expanded_url"):
            if u.get("url"):
                text = text.replace(u["url"], u["expanded_url"])
            links.append({"url": u["expanded_url"], "relation": "links_to"})
    parts = [text] if text else []
    if (card := post.get("card") or {}).get("title"):
        parts.append(f"Link preview: {_label(card['title'])}" + (f" — {_label(card['description'])}" if card.get("description") else ""))
    if (quoted := post.get("quoted_tweet") or {}).get("full_text"):
        name = (quoted.get("author") or {}).get("screen_name")
        parts.append("\n".join("> " + line for line in [f"Quoted post{f' by @{_label(name)}' if name else ''}:", *_plain(quoted["full_text"]).splitlines()]))
        if quoted.get("tweet_id"):
            links.append({"url": _address(quoted["tweet_id"]), "relation": "quotes"})
    for m in post.get("media") or []:
        if str(m.get("url")).startswith("https://"):
            alt = ": " + _label(m["alt_text"]) if m.get("alt_text") else ""
            parts.append(f"[{_label(m.get('type')) or 'media'}{alt}]({m['url'].split()[0]})")
    return "\n\n".join(parts), links
