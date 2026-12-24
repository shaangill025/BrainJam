"""Compare the answers of a model with the frozen labels and with the rules. Usage: python experiments/claim-rules/score_model.py"""
import json
from pathlib import Path

from score import interval

HERE = Path(__file__).parent


def main():
    for name in ("httpx", "uvicorn"):
        result = json.loads((HERE / f"{name}.result.json").read_text())["claims"]
        truth = {k: v["label"] == "affected" for k, v in result.items()}
        alarms = {"rules": {k for k, v in result.items() if v["reasons"]}}
        for f in sorted((HERE / "answers").glob(f"{name}.*.json")):
            alarms[f.stem.removeprefix(f"{name}.")] = {k for k, v in json.loads(f.read_text()).items() if v["answer"] != "unaffected"}
        yes, no = {k for k in truth if truth[k]}, {k for k in truth if not truth[k]}
        for g, ids in {"all": set(truth), "blind": {k for k in truth if k[0] in "HV"}}.items():
            print(f"\n{name}, {g}: {len(yes & ids)} affected, {len(no & ids)} unaffected")
            for who, a in alarms.items():
                a = a & ids
                print(f"  {who:14} found {interval(len(a & yes), len(yes & ids)):28} false alarms {interval(len(a & no), len(no & ids)):28} precision {interval(len(a & yes), len(a))}")
        for who, a in alarms.items():
            print(f"  {who}: missed {sorted(yes - a)}" + (f", false alarms {sorted(a & no)}" if who != "rules" else ""))
        models = [a for who, a in alarms.items() if who != "rules"]
        print("  found by the rules and by no model:", sorted((alarms["rules"] & yes) - set().union(*models)))


if __name__ == "__main__":
    main()
