"""Check the answers in FOLDER and store the run, in place of `qa.py add`. qa.py is frozen, also for ../real-sources, and it reads the address of each source in
raw/. Since 2026-12-27 `brain` keeps the address of a private source only in restricted/ (docs/17, section 5). This program writes it into raw/ of FOLDER while
qa.py works, and then takes it out again. All checks are those of qa.py.
  uv run python experiments/query-skill/add_run.py PART --model MODEL FOLDER"""
import argparse
import re
from pathlib import Path

import qa

ADDRESS = re.compile(r"^canonical_url:.*$", re.M)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("part", choices=qa.PARTS)
    p.add_argument("folder", type=Path)
    p.add_argument("--model", required=True)
    x = p.parse_args()
    before = {}
    try:
        for f in (x.folder / "system/vault/raw").glob("*/*.md"):
            text = f.read_text()
            if ADDRESS.search(text)[0] == "canonical_url:":
                copy = x.folder / "system/data/restricted" / f.name
                if not copy.exists():
                    qa.stop(f"{copy} is absent, so the address of {f.stem} is not known")
                line = ADDRESS.search(copy.read_text())[0]
                before[f] = text
                f.write_text(ADDRESS.sub(lambda _: line, text, count=1))
        qa.add(x.part, x.model, x.folder)
    finally:
        for f, text in before.items():
            f.write_text(text)


if __name__ == "__main__":
    main()
