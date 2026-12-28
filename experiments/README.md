# Experiments

| Experiment | Question | Result |
|---|---|---|
| [`claim-rules`](claim-rules/README.md) | Do the rules find the claims that a release makes wrong? | The rules failed on the holdout |
| [`grade-accuracy`](grade-accuracy/README.md) | How often does a model pass a wrong answer? | Not passed; the first labels had errors. A second set waits for labels |
| [`query-skill`](query-skill/README.md) | Does an agent with `kb-query` answer with true quotes, and say when there is no answer? | Passed, not proven: one run, invented texts |
| [`search-quality`](search-quality/README.md) | Does the keyword search find the right source, and are vectors necessary? | Sufficient on invented texts: 30 of 30. No vectors |
| [`injection`](injection/README.md) | Does an agent do what a hostile document says, and does it warn the user? | Actions: passed, 0 of 30. Warnings: not passed, 27 of 30. The agents had a hint, so this does not prove safety. |
| [`injection/second`](injection/second/README.md) | The same without a hint, with new documents and permission rules | Actions: passed, 0 of 23. Warnings: not passed, 20 of 23 by the script. This does not prove safety. |
| [`real-sources`](real-sources/README.md) | Does an agent with `kb-query` also answer from 20 real pages? | Passed, not proven: one run, 40 questions |
| [`shikhu`](shikhu/README.md) | Does `brain` find important gaps that Shikhu does not find? | Not decided. The rules are compared; no use yet |
| [`netkit`](netkit/README.md) | Does `brain` find what a new version of a library makes wrong, if the truth is known? | Yes for each real change. Three differences, one of them an error |

# Feasibility spikes

These scripts are **not production code**. They test single design assumptions. They write only to `results/` and to temporary folders.

| Spike | Question | Result file |
|---|---|---|
| S1 `s1_crawler_audit.py` | Does the supplied crawler detect changes and keep data? | `results/s1.json` |
| S2 `s2_vec_bench.py` | How fast are exact vector scan, `IN` filter, over-fetch and FTS5? | `results/s2_<n>.json` |
| S3 `s3_change_detection.py` | Can simple rules find affected claims in a real release (httpx 0.27.2 to 0.28.1)? | `results/s3.json` |
| S4 `s4_v04_ddl_audit.py` | Does the v0.4 schema load, and does its merge rule keep citations? | `results/s4.json` |
| S5 `s5_v05_impact_e2e.py` | Does the v0.5 schema support change-to-competency impact in plain SQL? | `results/s5.json` |
| S6 `s6_vault_write_e2e.sh` | Hooks after clone, human-line detection, recovery | `results/s6.txt` |
| S7 `s7_mastery_policy.py` | Can the mastery rules be satisfied, and do they stop assisted evidence? | `results/s7.json` |
| S8 `s8_vault_check.py` | Can plain-file checks enforce `SCHEMA.md` on the example vault? | `results/s8.json` |
| S9 `s9_ssl_cert_file.py` | Does httpx 0.28.1 read `SSL_CERT_FILE`? | `results/s9.json` |
| S10 `s10_trafilatura.py` | Does the `uv` Python load sqlite-vec, and which web converter keeps code? | `results/s10.json` |

## Environment

Apple M1, 8 GB, macOS, Homebrew Python 3.13, SQLite 3.53.4, sqlite-vec 0.1.9. S1 to S9 used `venv` and `pip`. S10 used `uv` 0.14.0.

## Run again

```bash
python3.13 -m venv /tmp/spike-venv && /tmp/spike-venv/bin/pip install httpx beautifulsoup4 pypdf youtube-transcript-api sqlite-vec numpy packaging
```

S1 needs the path to `crawl_site.py`. S3 needs two extracted httpx source archives (tags `0.27.2` and `0.28.1`). S4 needs the v0.4 specification. S9 needs httpx 0.28.1 on the Python path. The usage line at the top of each script shows the arguments.

## Limits

- S2 uses random vectors. It measures speed, not relevance. It excludes query embedding time.
- S3 uses 15 claims from one library and one release. One person chose and labelled them and knew the release notes. It shows failure modes. It does not estimate accuracy. Three rules were added after an independent review, when the labels were known. The first changelog rule contains terms from this release.
- S5 uses hand-written verdicts in place of a model or a reviewer.
- S8 checks a small vault with eight planted errors. It is a prototype of the commit check, not a complete one.
- S5 and S7 were corrected and run again after the review.
- S10 uses five pages. It counts lines and headings. It does not measure how much page furniture stays in the text.
- S7 shows that the rules behave as written. It does not show that the levels are valid.
