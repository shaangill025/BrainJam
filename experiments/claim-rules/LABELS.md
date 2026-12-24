# How to label a claim

A claim is a statement that was correct for the old release, with a quote from the old documentation. The label says if a person who has this statement in their notes must correct it or add to it when they use the new release.

| Label | Meaning |
|---|---|
| `affected` | With the new release, the statement is wrong or incomplete in a way that matters: the behaviour, default, name, argument, limit, requirement or way to do it changed; it was removed; or it still works but is now deprecated |
| `unaffected` | The statement is still correct. This is so also if the documentation removed or rewrote the text, or if something else on the same page or about the same option changed. |
| `uncertain` | The sources do not permit a decision |

Rules:

1. Judge the **statement** (`text`), not the quote. The quote only shows where it came from.
2. The source code of the new release decides. The changelog and the documentation help to find the place. If the documentation and the code disagree, the code is right.
3. A bug that was corrected makes a statement affected only if the statement describes the old behaviour.
4. A new additional option does not affect a statement, unless the statement says or clearly implies that there was no other way.
5. A statement about history ("version X added Y") is judged by what it says about the behaviour now. If Y still exists in the same form, it is unaffected.
6. Give a reason of one sentence with the place that decides, for example `config.py`, `Config.__init__`.
