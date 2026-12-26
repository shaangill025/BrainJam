# ADR-0023 — Full go for currency in daily use

Status: Accepted, 2026-12-26. New. User decision.

## Context

Phase 2 ends with a decision about Architecture 4 ([20](../20-architecture-4-validation-experiment.md)). The test did not pass its own limits. On the Uvicorn holdout, the program found 20 of 24 affected claims (83%, limit 85%), and 20 of its 31 alarms were correct (65%, target 80%). A plain model comparison was as good, so it had replaced most of our rules before.

For the 40 claims that were written without knowledge of the new release, the program found 3 of 4, with 7 false alarms. The rule for lost quotes gave each of the 7. The benefit of targeted relearning (E5) is not tested, and no real change needed a verdict yet.

The alternatives were a trial of at most eight weeks before more work (this was the recommendation), and a stop with only a "source changed" notice.

## Decision

Build Phase 7, in this order:

1. Better alarms: sort them, show what is not monitored (BL-57), and do a second independent test (BL-62).
2. Effect on pages, learning files and questions (BL-59), relearning (BL-60), and the review queue of Phase 4 (BL-41).
3. Six states (BL-61) and the weekly digest (BL-58).
4. One month of use, with at least three real releases.

**Checkpoint after step 1.** If the new test finds fewer than 75% of the affected claims, stop and ask the user before step 2.

**Result of the checkpoint, 2026-12-26:** 25 of 25 affected claims of Pydantic were found ([data and limits](../../experiments/claim-rules/PYDANTIC.md)). Step 2 can start.

A person still gives each verdict, and `brain` starts no check by itself.

## Consequences

Phase 7 starts with a known weakness, so a claim without an alarm is not proved to be correct. The other open tasks of Phase 4 do not block it.

## Reconsider when

The checkpoint fails, or after the month of use the user does not want to continue the weekly check.
