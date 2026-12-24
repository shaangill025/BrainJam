# 04 — Gap Analysis

## 1. Target against current state

| # | Needed capability | Best existing asset | Gap | Phase |
|---|---|---|---|---|
| G1 | Working wiki with ingest, query, lint | Karpathy pattern (P) | All tooling | 1 |
| G2 | Reliable extraction with headings and code | `crawl_site.py` (V, defective) | New HTML path, collision-free names, status checks | 1 |
| G3 | Immutable source revisions | None | Build | 1 |
| G4 | Safe wiki writes and recovery | v0.4 hook idea (R) | Transaction, reconcile, human-line guard | 1 |
| G5 | Batch import of bookmarks and courses | v0.4 (R), crawler (V) | Connectors, jobs, triage | 3 |
| G6 | Search over wiki and evidence | v0.4 (R) | Build. Latency is measured. Relevance is not. | 4 |
| G7 | Audit trail of what the learner showed | Socratic session notes (P) | Items, attempts, assistance, grades | 2 (thin), 5 |
| G8 | Defensible mastery levels | Socratic rubric (P) | Coded policy | 2 (thin), 5 |
| G9 | Review scheduling | Date field only (A) | FSRS adapter | 5 |
| G10 | Change detection | None | Section diff, claim candidates, changelog intake | 2 (thin), 7 |
| G11 | Change-to-competency impact | None | Claim links and reassessment records | 2 (thin), 7 |
| G12 | Version applicability | None | Lock-file reader, specifier match | 2 (thin), 8 |
| G13 | Evidence that teaching works | None | Delayed and transfer checks, N-of-1 design | 9 |
| G14 | Security boundary for untrusted text | Delimiters (R) | Capability separation | 1, 4 |
| G15 | Backup, restore, rebuild | v0.4 (R) | Include learner export and restore drill | 1 |

## 2. Gaps that software alone cannot close

- **Reliable mastery measurement for one person.** Data is sparse. The system can record evidence and state uncertainty. It cannot produce a validated score.
- **Assistance outside the system.** The tutor sees only what happens in its session. Other help is self-reported.
- **Documentation that is wrong.** In the httpx 0.28.1 release, the TLS page says the client does not read `SSL_CERT_FILE` automatically. The released code does read it ([S9](18-evaluation-and-benchmarking.md)). Text comparison would report a behaviour change that did not happen.
- **Undocumented changes.** If no monitored source mentions a change, the system cannot see it.

## 3. Highest-risk gaps

G10 and G11 carry the product hypothesis and have no prior asset. The plan tests them in Phase 2, before batch import and before hybrid retrieval.
