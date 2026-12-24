# R2: Competitive landscape

Checked date for every row (R2-01 to R2-46): 2026-12-23.

## Summary

- The broad claim "nobody links source change to an individual's demonstrated understanding" is **false**. Shikhu, Grok-map and Understanding Map already do it for code. All three are MIT and appeared between June and November 2026.
- Regulated industry has long linked document revision to retraining. Veeva has a documented workflow for it. Whitehall claims AI-drafted change training with version-linked records.
- What we did not find is the full combination: any source type, claim-level change analysis, misconception history, assisted versus independent evidence, dependency reach, targeted reassessment, and measured learning effect.
- That is a narrower and weaker position. It is a combination of known parts, not a new category.
- The wiki, the Socratic tutor, scheduling and local search are commodities.

## Moat elements

| Code | Element | Code | Element |
|---|---|---|---|
| M1 | Version-aware evidence | M6 | AI-assisted vs independent attribution |
| M2 | Individually demonstrated understanding | M7 | Project dependency awareness |
| M3 | Historical misconceptions | M8 | Targeted reassessment after a source changes |
| M4 | Retention | M9 | Validated learning effectiveness |
| M5 | Practical performance | M10 | Longitudinal outcomes |

"Partial" means the element exists in a weaker form. "Vendor claim" means the page is marketing and we did not test it. Confidence is about our reading of the cited source, not product quality.

## Landscape table

### Change-aware learning (closest)

| ID | Product | What it does | Moat relation | Licence | URL | Confidence |
|---|---|---|---|---|---|---|
| R2-01 | Shikhu (31 stars, v0.7.0) | Quizzes a developer on repo files. A correct, user-approved answer becomes "golden". A file change marks its questions stale. Mastered questions return first for re-validation; a wrong answer removes golden status. Python hashing ignores comments and docstrings. A push hook can block unquizzed changes. | M1, M2, M8; partial M7 (cross-file questions), M10 (attempt log) | MIT | https://github.com/arjunpatel7/shikhu | High: docs, staleness code and schema read |
| R2-02 | Grok-map (15 stars) | Traces AI-written lines through git. Stores who passed a quiz on which lines. Changing a line or its neighbours voids that understanding. Older than 180 days shows as fading. Has MCP, CI and editor plugins. | M1, M2, M8; partial M4, M6 (who wrote the code, not how the learner performed) | MIT | https://github.com/Aadithya-kl/grokmap | High: README |
| R2-03 | Understanding Map (2 stars) | Scores each person per code zone. Level falls with time and with the share of changed files. Ranks zones by importers, churn and fixes. Prompts a check after agent edits. | M1, M2, M7, M8; partial M4, M6 | MIT | https://github.com/amit429/understanding-map | High: README and scoring code |
| R2-04 | Examen | Codebase quiz with weak-topic drills. Its README says the drift check was removed because it flagged every blast-radius question. | M2; a warning for M7 and M8 | MIT | https://pypi.org/project/examen/ | High |
| R2-05 | Veeva Vault Training (TRIA) | A revised document opens a training impact assessment. A person decides on quiz updates and new assignments. A job then issues them. | M1, M8 at requirement level; quiz can be excluded | Proprietary | https://quality.veevavault.help/en/gr/57229/ | High: product help |
| R2-06 | Whitehall AI Training & Competency Assistant | Vendor claim: detects substantive SOP changes, drafts training and assessment for review, links records to document version, and remediates each person's errors. | M1, M2, M8; partial M3 | Proprietary | https://www.whitehalltraining.com/training-competency-assistant | Medium: marketing only |
| R2-07 | Ideagen Training | Vendor claim: a procedure update triggers retraining; competency is correlated with incidents. | M1, M8; partial M5, M9 | Proprietary | https://ideagen.com/solutions/quality/training-management | Medium |
| R2-08 | NAVEX One RCM | Vendor claim: maps regulatory updates to policies, controls and training programs. | M1, partial M8; no individual evidence seen | Proprietary | https://www.navex.com/en-gb/company/press-room/navex-introduces-navex-one-regulatory-change-management-to-turn-regulatory-noise-into-governed-action/ | Medium |
| R2-09 | Microsoft certification renewal | Yearly free, open-book assessment focused on recent technology changes. | M1, M2, M8 per role; not based on personal gaps | Proprietary | https://learn.microsoft.com/en-us/credentials/certifications/renew-your-microsoft-certification | High |

### Wikis and local retrieval

| ID | Product | What it does | Moat relation | Licence | URL | Confidence |
|---|---|---|---|---|---|---|
| R2-10 | Karpathy LLM Wiki | A pattern, not a product. Immutable sources, LLM-owned wiki, schema file; ingest, query, lint. Lint looks for claims superseded by newer sources. | Partial M1; no learner | No licence stated in the text | https://gist.github.com/karpathy/442a6bf555914893e9891c11519de94f | High |
| R2-11 | qmd (32k stars) | On-device BM25, vector search and reranking over markdown. CLI and MCP. | None; infrastructure | MIT | https://github.com/tobi/qmd | High |
| R2-12 | claude-obsidian (17k) | Obsidian wiki skills with source records, lint and journalled, reversible writes. | Partial M1 | MIT | https://github.com/AgriciDaniel/claude-obsidian | High |
| R2-13 | atomicstrata/llm-wiki-compiler (2.3k) | Compiles sources to a wiki. Tracks fresh, stale and orphaned pages. Repairs stale pages. A changed source withdraws concepts it no longer supports. | Strong M1; no learner | MIT | https://github.com/atomicstrata/llm-wiki-compiler | High: README |
| R2-14 | lucasastorian/llmwiki (1.8k) | Local or hosted wiki through MCP, with a citation graph and stale-page query. | Partial M1 | Apache-2.0 | https://github.com/lucasastorian/llmwiki | High |
| R2-15 | Astro-Han/karpathy-llm-wiki (3.0k) | Skill with citations and lint. Rejects source-hash tracking because raw files are immutable. | Partial M1 | MIT | https://github.com/Astro-Han/karpathy-llm-wiki | High |
| R2-16 | kytmanov/obsidian-llm-wiki-local (863) | Ollama wiki. Recompiles only articles tied to a changed note. Preserves hand edits. | Partial M1 | MIT | https://github.com/kytmanov/obsidian-llm-wiki-local | High |
| R2-17 | SwarmVault (748) | Local graph wiki with claim provenance, contradiction flags, approval bundles and code blast radius. | M1, M7; no learner | MIT | https://github.com/swarmclawai/swarmvault | High: README |
| R2-18 | Relearn (0 stars) | Karpathy-style vault plus recap loop. Records misconceptions as recovery hints. Raises level only after a checked explanation. | M2, M3, partial M4 | MIT | https://github.com/sungheeyoon/relearn | High: README |
| R2-19 | Obsidian | Local markdown app. Free for commercial use; paid Sync and Publish. | Host, not rival | Proprietary | https://obsidian.md/license | High |

Two popular wiki repos have licence problems. `NicholasSpisak/second-brain` shows no licence. `sdyckjq-lab/llm-wiki-skill` shows an MIT badge, but we found no licence file. Do not copy from either until that is resolved.

### Tutors, retention and learner models

| ID | Product | What it does | Moat relation | Licence | URL | Confidence |
|---|---|---|---|---|---|---|
| R2-20 | Jane Street socratic-tutor (repo 21k) | Diagnostic, 0-5 skill map, two or more independent checks per level, spaced review, final assessment, "save state" with misconception notes. | M2; partial M3, M4, M5, M6 (level 3 "with help", 4 "independently") | MIT, © 2026 Jane Street Group, LLC | https://github.com/janestreet/agent_skills | High: skill and licence read |
| R2-21 | bevibing/tutor-skills (1.5k) | Builds an Obsidian study vault from documents or code. Multiple-choice rounds. Stores attempts and error notes per concept. | M2, M3 | MIT | https://github.com/bevibing/tutor-skills | High |
| R2-22 | DeepTutor (69k) | Tutoring workspace: mastery paths with gates, question bank, editable memory with evidence links. | M2; partial M3, M4, M10 | Apache-2.0 | https://github.com/HKUDS/DeepTutor | Medium: README |
| R2-23 | Socratui (30) | Terminal tutor. Levels need independent checks. Concept reviews lower levels. Anki export. Credits Jane Street. | M2, M4; partial M10 | MIT text; GitHub does not classify it | https://github.com/nodo-labs-uk/socratui | High |
| R2-24 | learn-codebase (129) | Socratic codebase tutor with mastery states and review queue. | M2, M4 | MIT | https://github.com/ktaletsk/learn-codebase | High |
| R2-25 | Atrophy (4) | Separates own from AI commits by statistical signals. Shows which skills fade. Sets weekly challenges. | M6, partial M4, M5, M10 | MIT | https://github.com/kvcops/Atrophy | Medium: accuracy untested |
| R2-26 | Adaptive Upskill (7) | Append-only evidence file. Scripts, not the model, compute mastery. Separates unknown from weak. Admits its thresholds are unvalidated. | M2, M4, partial M5 | MIT | https://github.com/aslla77/adaptive-upskill | High: README |
| R2-27 | Gemini Notebook (was NotebookLM) | Source-grounded flashcards and quizzes. Remembers progress and offers missed cards again. Sources can auto-sync, but existing outputs do not change when a source does. | M2, partial M4; explicit M8 gap | Proprietary | https://support.google.com/notebooklm/answer/16215270 and https://support.google.com/notebooklm/answer/16958963 | High |
| R2-28 | ChatGPT study mode | Guiding questions, quizzes, feedback. May use memory. | Partial M2, M4 | Proprietary | https://help.openai.com/en/articles/11780217-chatgpt-study-mode | High |
| R2-29 | Claude Learning mode | Socratic questioning inside Projects, per the 2025 launch page. | Partial M2 | Proprietary | https://www.anthropic.com/news/introducing-claude-for-education | Medium: old page |
| R2-30 | Gemini Guided Learning | Questions, step-by-step help, quizzes. | Partial M2 | Proprietary | https://blog.google/outreach-initiatives/education/guided-learning/ | Medium: launch page |
| R2-31 | Anki | Spaced repetition with FSRS retention targets. | M4, M10 | AGPL-3.0-or-later, with exceptions | https://docs.ankiweb.net/deck-options.html | High |
| R2-32 | Area9 Rhapsode | Vendor claim: predicts what each learner will forget and refreshes it. | M2, M4 | Proprietary | https://blog.area9lyceum.com/pt-1.refresh-as-an-adaptive-learning-strategy-gauging-what-learners-learn-and-how-much-they-forget | Medium |
| R2-33 | Math Academy | Vendor claim: knowledge profile over a topic graph with spaced repetition. | M2, M4 | Proprietary | https://www.mathacademy.com/how-our-ai-works | Medium |

### Docs, enterprise and skills platforms

| ID | Product | What it does | Moat relation | Licence | URL | Confidence |
|---|---|---|---|---|---|---|
| R2-34 | DeepWiki | Generates repo wikis with diagrams and source links. The page did not state a refresh rule. | Partial M1 | Proprietary | https://docs.devin.ai/work-with-devin/deepwiki | High |
| R2-35 | Swimm | Syncs snippets in CI and flags docs that need review. | M1 | Proprietary | https://docs.swimm.io/features/keep-docs-updated-with-auto-sync | High |
| R2-36 | Mintlify | Agent runs when code merges and proposes doc changes. | M1 | Proprietary | https://www.mintlify.com/docs/agent/workflows | High |
| R2-37 | Factory Wiki | CI regenerates a repo wiki on every push to the default branch. | M1 | Proprietary | https://docs.factory.com/software-factory/wiki/auto-refresh.md | High |
| R2-38 | Glean | Vendor claim: permission-aware search and a graph of people, projects and documents. | Partial M7 | Proprietary | https://www.glean.com/product/enterprise-graph | Medium |
| R2-39 | Workera, with Degreed | Vendor claim: verified scores write to a Degreed profile; the next assessment shows whether the gap closed. | M2, M10, partial M9 | Proprietary | https://www.workera.ai/platform/integrations/degreed | Medium |

### Research, memory and patents

| ID | Source | Finding | Moat relation | URL | Confidence |
|---|---|---|---|---|---|
| R2-40 | Graphiti / Zep (Apache-2.0, 34k) | Facts have validity windows and provenance. Old facts are invalidated, not deleted. | M1 building block | https://github.com/getzep/graphiti and https://arxiv.org/abs/2501.13956 | High |
| R2-41 | EduGraph, Nov 2026 | Versioned K-12 concept graph with append-only learner evidence. The part we read describes no reassessment after a graph revision. Measures agreement, not learning gain. | M1, M2, partial M3 | https://arxiv.org/abs/2611.37200 | Medium: last fifth unread |
| R2-42 | Negotiated learner models | Proposes negotiation to keep multi-source learner models accurate. | M2; design input | https://www.ncbi.nlm.nih.gov/pmc/articles/PMC6302918/ | Medium: opening only |
| R2-43 | Concept drift in knowledge tracing | Four model families can degrade on later data. Bayesian tracing was most stable. | Warning for M10 | https://arxiv.org/abs/2511.00704v2 | Medium: abstract |
| R2-44 | Anthropic coding-skills trial | The AI group scored 17% lower on a quiz. How people used AI mattered. | Supports M6 | https://www.anthropic.com/research/AI-assistance-coding-skills | High |
| R2-45 | (Im)Paired Programming | 54 students. Agents helped first-task completion but harmed understanding. | Supports M6 | https://arxiv.org/abs/2607.26375 | Medium: abstract |
| R2-46 | US11715385B2 and US11107363B2 | Describe telling a returning learner that a learning object was replaced, or a map updated. We read descriptions, not claims. This is not legal advice. | Partial M8 | https://patents.google.com/patent/US11715385B2/en and https://patents.google.com/patent/US11107363B2/en | Medium |

## Commodity capabilities

Do not sell these as differentiators.

- Turning sources into a linked markdown wiki with citations and lint.
- Stale-page detection and rebuild.
- Local hybrid search.
- Socratic questioning, quizzes, flashcards and spaced repetition.
- 0-5 skill maps with strict promotion rules. At least two repos already adapt the Jane Street skill.
- Generated repo documentation that refreshes on change.
- Temporal facts with provenance.
- Version-linked training completion records, in regulated industries.

## Closest prior art to change-aware competency maintenance

**1. Shikhu is the direct hit.** It stores personal evidence, detects a content change, revokes confidence and re-tests first. It even filters out cosmetic Python edits. If our MVP is "quiz me again when this file changes", it already exists.

Its limits are real but closable. It works on code files, mostly with multiple choice. The user decides whether a question is good enough to count. We saw no misconception history, time decay or learning-outcome study in what we read.

**2. Grok-map is finer grained.** It binds evidence to lines and their context. It also has team, CI and editor support. It measures codebase debt first and the person second.

**3. Understanding Map adds dependency importance.** Its danger ranking uses importers, churn and fixes. Its decay combines time and change. This overlaps with our dependency-aware prioritisation.

**4. Veeva proves the enterprise workflow.** Source revision, impact assessment, decision and reassignment form one audited path. The unit is a training requirement and an assignment, not a person's specific belief. A reviewer can skip the quiz.

**5. Whitehall is the closest claimed enterprise bundle.** It claims change detection, assessment generation, version-linked records and personal remediation. We could not verify any of it.

The three code tools have few stars, so demand is unproven. They also show that a small team can build the basic loop quickly.

## Gaps we found no product covering

This is absence of evidence. We ran limited searches, read public pages and did not use the products. Private enterprise features may exist.

1. **Cross-source change reach.** One change in a paper, RFC or library mapped to claims, then to one person's evidence, then to their projects.
2. **Semantic materiality.** Deciding whether a change alters what the learner must know. Current tools mostly use hashes, lines or human review.
3. **Misconception-aware reassessment.** Using a past error to choose the question after a change.
4. **Performance attribution.** Recording whether each piece of evidence was independent, hinted or AI-assisted. Grok-map and Atrophy attribute code. Jane Street's levels separate help from independence, but only in a prompt.
5. **Closed-loop effect.** Showing that targeted reassessment beats ordinary review on delayed, independent tasks.
6. **All ten elements together.** We found no product doing this. That alone does not show that anyone wants it.

**Verdict:** the original hypothesis survives only in narrowed form. Defensible wording: "We maintain claim-level, attributed competency evidence across changing sources, and we test whether targeted relearning improves independent work." Avoid "first change-aware learning system".

## Moat analysis

| Lens | Assessment |
|---|---|
| Useful functionality | Strong for one person tracking fast-moving fields. Change alerts tied to personal evidence are clearly useful. |
| Technical sophistication | Moderate. Hashing, graphs, scheduling and LLM grading are known parts. |
| Hard engineering | Semantic change classification, low false-alarm rates, stable claim identity and trustworthy grading. Examen's retreat shows that naive dependency reach is noisy. |
| Personal utility | Potentially high even with no market. |
| Retention | An evidence history gains value with use. This is habit value, not lock-in, if export is honest. |
| Exclusive data | Weak by design. Each user holds their own data. We hold no pooled dataset unless users opt in. |
| Commercial defensibility | Weak today. Possible sources are validated outcome evidence, trusted assessment design, regulated workflow integration and brand. |

**Local ownership cuts against the usual moats.**

- Plain markdown and open schemas make leaving easy. That builds trust and lowers switching cost.
- One user's vault does not improve another's. There are no natural network effects.
- We cannot tune grading or materiality on user data we never see.
- Opt-in sharing of de-identified evidence could help. It would be small and self-selected, and it carries privacy risk.
- Shared source-change packs could create a modest network effect. They hold public facts, so they are copyable.

**Platform risk is high.** Gemini Notebook already has synced sources, quizzes and progress. Its help page says outputs do not change after a source update. Closing that gap looks like a product decision, not a research problem. This is our inference.

The most durable asset would be **evidence that the method works**. That takes time and honest measurement. It is also publishable, so it supports reputation more than exclusion.

## Distribution options

| Option | Fits | Main benefit | Main weakness |
|---|---|---|---|
| Fully OSS | Personal use, credibility | Trust and fast feedback; matches the field | Little revenue; easy to fork |
| Open core | Local engine free; paid change packs or team features | Keeps local trust with a revenue path | Free core may be enough |
| Individual commercial app | Polished single-user product | Simple offer | Competes with free tools and bundled study modes |
| Local-first pro subscription | Encrypted sync, monitored sources, mobile review | Obsidian shows paid add-ons around a free local app | Must deliver continuing service value |
| Enterprise self-hosted | Regulated or security-sensitive teams | Privacy fit; clear budget | Validation, integration and support cost; Veeva is entrenched |
| Managed enterprise | Training and competency owners | Highest contract potential | Conflicts with local ownership; worker-surveillance risk |

**Recommendation:** start fully OSS for personal use, with a permissive licence and open evidence schema. Keep open core possible. Defer enterprise until change-to-reassessment precision and learning benefit are shown.

## Experiments that could disprove the moat

1. **Shikhu baseline.** Use Shikhu and our prototype on the same changing repo for four weeks. If ours finds no additional important gaps, the code use case is not differentiated.
2. **Materiality test.** Label real revisions across docs, RFCs and libraries. Compare our classifier with hash-only and plain-LLM baselines. If false alarms match hashing, change awareness is noise.
3. **Targeted versus ordinary review.** Randomise changed concepts to targeted reassessment or normal spaced review. Test later with unaided tasks. No gain removes the core claim.
4. **Attribution value.** Predict later independent performance with and without assistance labels. If labels add nothing, drop M6 as a selling point.
5. **Bundle substitution.** Give users a folder, a general coding agent, qmd, Anki and one short skill file. If they match our results with little effort, the integration is not a moat.
6. **Willingness to continue.** Offer a small group the tool, then remove reminders. Later ask for payment or export. If use stops, or people keep only the wiki, the competency layer lacks demand.

## Access limits

- We did not install or run any third-party code. OSS findings come from READMEs, docs and selected source files.
- Vendor products were not tested. We had no demo or customer access.
- The FAA AC 120-53C page returned HTTP 403. Aviation differences training is a likely precedent but is not used as evidence here.
- The Bull and Kay SMILI page loaded without usable text. We make no claim from it.
- The Workera platform page and a guessed Degreed Maestro page returned 404. We used Workera's integration page instead. Degreed's own current features are not assessed.
- We read about four fifths of EduGraph.
- We found no current Claude learning-mode help page. The entry relies on the launch page.
- Patent claims, legal status and freedom to operate were not reviewed.
- Search was in English and mostly single-pass. Compliance.ai, Regology and Ascent were not covered.
- Star counts are rounded snapshots.
