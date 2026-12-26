"""Score the two groups in which `brain claim list --recheck` shows the alarms, from the stored answers. Usage: python experiments/claim-rules/score_groups.py"""
import json
from pathlib import Path

HERE = Path(__file__).parent
claims = json.loads((HERE / "uvicorn.result.json").read_text())["claims"]
model = {k for k, v in json.loads((HERE / "answers/uvicorn.opus-task.json").read_text()).items() if v["answer"] != "unaffected"}
lost = {k for k, v in claims.items() if any(r.startswith("quote_gone") for r in v["reasons"])}
for name, ids in {"all": set(claims), "blind": {k for k in claims if k[0] in "HV"}}.items():
    for group, found in {"read first": model, "read later": lost - model, "no alarm": set(claims) - model - lost}.items():
        print(f"{name:6} {group:11} {len(found & ids):3} claims, {sum(claims[k]['label'] == 'affected' for k in found & ids)} affected")
