-- state.sqlite: AUTHORITATIVE structured state. Back up. Never rebuild from the vault.
-- Every connection MUST run: PRAGMA foreign_keys=ON; PRAGMA recursive_triggers=ON; PRAGMA busy_timeout=5000;
-- recursive_triggers makes INSERT OR REPLACE fire the delete triggers. Without it, REPLACE could rewrite an attempt.
-- Timestamps: ISO-8601 UTC text. IDs: see 09-data-model-and-ownership.md section 2.
PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;
PRAGMA recursive_triggers = ON;

CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL) STRICT;
INSERT INTO meta VALUES ('schema_version','6');

-- ===== EVIDENCE (identity registry in core; written by acquire, or by `doctor` from raw/ frontmatter) =====
CREATE TABLE document (
  doc_id        TEXT PRIMARY KEY,                       -- x_<id> | res_<12 hex> | file_<12 hex>
  kind          TEXT CHECK (kind IN ('post','web','video','pdf','book','repo','note','changelog')),  -- NULL until fetched
  origin        TEXT NOT NULL,                          -- connector name
  canonical_url TEXT UNIQUE,
  title TEXT, author TEXT, published_at TEXT,
  authority     TEXT NOT NULL DEFAULT 'unknown' CHECK (authority IN ('normative','primary','secondary','opinion','unknown')),
  sensitivity   TEXT NOT NULL DEFAULT 'public' CHECK (sensitivity IN ('public','licensed','private')),
  subject       TEXT,                                   -- versioned thing described, e.g. pkg:pypi/httpx
  triage        TEXT NOT NULL DEFAULT 'indexed' CHECK (triage IN ('indexed','queued','synthesized','skipped')),
  refresh_policy TEXT NOT NULL DEFAULT 'never' CHECK (refresh_policy IN ('never','weekly','monthly','on_demand')),
  last_checked_at TEXT, etag TEXT, last_modified TEXT,
  merged_into TEXT REFERENCES document(doc_id),         -- a merged document stays and points to the survivor
  captured_at TEXT NOT NULL
) STRICT;

-- Any former identity (merged doc_id, t.co link, redirect, tracking variant) resolves here.
CREATE TABLE document_alias (
  alias TEXT PRIMARY KEY, doc_id TEXT NOT NULL REFERENCES document(doc_id),
  alias_kind TEXT NOT NULL CHECK (alias_kind IN ('url','doc_id')), created_at TEXT NOT NULL
) STRICT;

CREATE TABLE document_link (
  from_doc TEXT NOT NULL REFERENCES document(doc_id), to_doc TEXT NOT NULL REFERENCES document(doc_id),
  relation TEXT NOT NULL CHECK (relation IN ('links_to','quotes','replies_to','part_of','changelog_of','translation_of')),
  context TEXT, PRIMARY KEY (from_doc, to_doc, relation)
) STRICT;

CREATE TABLE collection (collection_id TEXT PRIMARY KEY, title TEXT NOT NULL, seed_url TEXT, scope_json TEXT NOT NULL CHECK (json_valid(scope_json)), created_at TEXT NOT NULL) STRICT;
CREATE TABLE collection_member (collection_id TEXT NOT NULL REFERENCES collection, doc_id TEXT NOT NULL REFERENCES document, position INTEGER, section TEXT, PRIMARY KEY (collection_id, doc_id)) STRICT;

-- Immutable. A new row for changed bytes OR a new extractor. Rows are never updated.
CREATE TABLE revision (
  rev_id        TEXT PRIMARY KEY,                       -- <doc_id>.r<N>
  doc_id        TEXT NOT NULL REFERENCES document(doc_id),
  seq           INTEGER NOT NULL,
  cause         TEXT NOT NULL CHECK (cause IN ('first_capture','source_changed','reextracted')),
  blob_sha256   TEXT NOT NULL,                          -- original bytes in blobs/
  body_sha256   TEXT NOT NULL,                          -- normalized body (NFC, LF)
  extractor     TEXT NOT NULL,                          -- name@version
  md_path       TEXT NOT NULL UNIQUE,                   -- raw/<kind>/<rev_id>.md
  subject_version TEXT,                                 -- e.g. 0.28.1 when the source is versioned
  effective_at  TEXT,                                   -- when it applies in the world (often unknown)
  observed_at   TEXT NOT NULL,                          -- when this system recorded it
  UNIQUE (doc_id, seq)                                  -- a page may return to an earlier body (A, B, A). The insert compares with the LATEST revision only.
) STRICT;
CREATE TRIGGER revision_immutable BEFORE UPDATE ON revision BEGIN SELECT RAISE(ABORT,'revision rows are immutable'); END;

-- ===== OPERATIONS (owner: core) =====
CREATE TABLE run (
  run_id TEXT PRIMARY KEY, op TEXT NOT NULL CHECK (op IN ('ingest','query','lint','learn','assess','relearn','refresh','rebuild','human','acquire','promote','change')),
  actor TEXT NOT NULL, model TEXT, started_at TEXT NOT NULL, ended_at TEXT,
  status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open','proposed','committed','failed','rolled_back')),
  workspace TEXT NOT NULL DEFAULT 'main' CHECK (workspace IN ('main','proposal')),   -- proposal = separate Git worktree
  base_commit TEXT, result_commit TEXT, tokens_in INTEGER NOT NULL DEFAULT 0, tokens_out INTEGER NOT NULL DEFAULT 0, cost_usd REAL NOT NULL DEFAULT 0
) STRICT;
CREATE UNIQUE INDEX one_open_vault_writer ON run((1)) WHERE status='open' AND workspace='main' AND base_commit IS NOT NULL;

CREATE TABLE job (
  job_id INTEGER PRIMARY KEY, stage TEXT NOT NULL CHECK (stage IN ('fetch','extract','index','triage','synthesize','impact')),
  target_id TEXT NOT NULL, input_key TEXT NOT NULL,     -- hash of inputs; a refresh has a new key
  status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','running','done','dead')),
  attempts INTEGER NOT NULL DEFAULT 0, lease_until TEXT, not_before TEXT, last_error TEXT, updated_at TEXT NOT NULL,
  UNIQUE (stage, target_id, input_key)
) STRICT;
CREATE INDEX job_poll ON job(status, not_before);

CREATE TABLE finding (                                  -- lint results and review queue
  finding_id TEXT PRIMARY KEY, rule TEXT NOT NULL, target TEXT NOT NULL,
  severity TEXT NOT NULL CHECK (severity IN ('error','warn','info')), basis TEXT NOT NULL CHECK (basis IN ('deterministic','llm')),
  detail TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open','accepted','fixed','dismissed')),
  decided_by TEXT, created_at TEXT NOT NULL, decided_at TEXT, UNIQUE (rule, target, detail)
) STRICT;

-- ===== TRACKED CLAIMS (text is owned by wiki Markdown; this is a registry + review state) =====
CREATE TABLE claim (
  claim_id TEXT PRIMARY KEY,                            -- clm-<8 base32>; equals the Obsidian block id
  page_id TEXT NOT NULL, text_sha256 TEXT NOT NULL,
  class TEXT NOT NULL CHECK (class IN ('sourced','synthesis','derivation','judgment','hypothesis','observation','experiment')),
  subject TEXT, applies TEXT,                           -- e.g. pkg:pypi/httpx  ,  >=0.18,<0.28
  valid_from TEXT, valid_to TEXT,                       -- only when no version axis exists (standards, laws)
  state TEXT NOT NULL DEFAULT 'current' CHECK (state IN ('current','under_review','superseded','retired')),
  successor_id TEXT REFERENCES claim(claim_id),         -- derived from [supersedes:: clm-x] in the successor's Markdown
  first_seen_commit TEXT, updated_at TEXT NOT NULL
) STRICT;
CREATE TABLE claim_evidence (
  claim_id TEXT NOT NULL REFERENCES claim, rev_id TEXT NOT NULL REFERENCES revision, quote TEXT NOT NULL, locator TEXT,
  stance TEXT NOT NULL DEFAULT 'supports' CHECK (stance IN ('supports','contradicts','qualifies')),
  verified_at TEXT, PRIMARY KEY (claim_id, rev_id, quote)
) STRICT;

CREATE TABLE claim_state_event (                        -- append-only history; `wiki revert` uses it to restore a state
  claim_id TEXT NOT NULL REFERENCES claim, at TEXT NOT NULL, old_state TEXT, new_state TEXT NOT NULL,
  run_id TEXT REFERENCES run, change_id TEXT REFERENCES change_event, by TEXT NOT NULL, PRIMARY KEY (claim_id, at, new_state)
) STRICT;

-- ===== LEARNER (owner: learner) =====
CREATE TABLE competency (
  competency_id TEXT PRIMARY KEY, statement TEXT NOT NULL, page_id TEXT, target_level INTEGER NOT NULL DEFAULT 4 CHECK (target_level BETWEEN 1 AND 5),
  active INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL
) STRICT;
CREATE TABLE competency_prereq (competency_id TEXT NOT NULL REFERENCES competency, prereq_id TEXT NOT NULL REFERENCES competency, PRIMARY KEY (competency_id, prereq_id), CHECK (competency_id <> prereq_id)) STRICT;
CREATE TABLE competency_claim (competency_id TEXT NOT NULL REFERENCES competency, claim_id TEXT NOT NULL REFERENCES claim, role TEXT NOT NULL CHECK (role IN ('required','supporting')), PRIMARY KEY (competency_id, claim_id)) STRICT;
CREATE TABLE item (
  item_id TEXT PRIMARY KEY, competency_id TEXT NOT NULL REFERENCES competency, version INTEGER NOT NULL DEFAULT 1,
  form TEXT NOT NULL CHECK (form IN ('mcq','recall','explain','derive','apply','debug','design','teach','transfer')),
  prompt TEXT NOT NULL, rubric TEXT NOT NULL, validator TEXT NOT NULL CHECK (validator IN ('key','tests','rubric_llm','rubric_human')),
  validity TEXT NOT NULL DEFAULT 'usable' CHECK (validity IN ('usable','ambiguous','invalid','obsolete')),   -- obsolete = valid for no version
  applies TEXT, created_at TEXT NOT NULL                -- version range, e.g. <0.28; an old item stays usable for old versions
) STRICT;
CREATE TABLE item_claim (item_id TEXT NOT NULL REFERENCES item, claim_id TEXT NOT NULL REFERENCES claim, PRIMARY KEY (item_id, claim_id)) STRICT;
CREATE TABLE session (session_id TEXT PRIMARY KEY, mode TEXT NOT NULL, goal TEXT, minutes_planned INTEGER, started_at TEXT NOT NULL, ended_at TEXT, resume_json TEXT CHECK (resume_json IS NULL OR json_valid(resume_json))) STRICT;  -- mode: study|socratic|drill|practice|exam|onboard|relearn
-- Append-only learning evidence.
CREATE TABLE attempt (
  attempt_id TEXT PRIMARY KEY, session_id TEXT REFERENCES session, item_id TEXT NOT NULL REFERENCES item, item_version INTEGER NOT NULL,
  response TEXT NOT NULL, criteria_json TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(criteria_json)),  -- binary rubric criteria with quoted evidence
  outcome TEXT NOT NULL CHECK (outcome IN ('correct','partial','incorrect','void')),
  assistance TEXT NOT NULL CHECK (assistance IN ('independent','open_book','hinted','guided','ai_produced')),
  assistance_basis TEXT NOT NULL CHECK (assistance_basis IN ('observed','self_report')),   -- set by the application
  error_kind TEXT CHECK (error_kind IN ('misconception','slip','gap','guess')),
  learner_confidence INTEGER CHECK (learner_confidence BETWEEN 0 AND 100),   -- asked before feedback
  grader TEXT NOT NULL CHECK (grader IN ('key','tests','llm','human')), grader_model TEXT,   -- set by the application, never by an MCP caller
  purpose TEXT NOT NULL CHECK (purpose IN ('diagnostic','practice','check','delayed','transfer','reassessment')),
  subject_version TEXT, seconds INTEGER, at TEXT NOT NULL
) STRICT;
CREATE TRIGGER attempt_append_only_u BEFORE UPDATE ON attempt BEGIN SELECT RAISE(ABORT,'attempts are append-only; add a grade_revision'); END;
CREATE TRIGGER attempt_append_only_d BEFORE DELETE ON attempt BEGIN SELECT RAISE(ABORT,'attempts are append-only'); END;
CREATE TABLE grade_revision (attempt_id TEXT NOT NULL REFERENCES attempt, outcome TEXT NOT NULL CHECK (outcome IN ('correct','partial','incorrect','void')), 
  error_kind TEXT CHECK (error_kind IN ('misconception','slip','gap','guess')), basis TEXT NOT NULL CHECK (basis IN ('llm','human','tests')),
  reason TEXT NOT NULL, by TEXT NOT NULL, at TEXT NOT NULL, PRIMARY KEY (attempt_id, at)) STRICT;
CREATE TRIGGER grade_revision_u BEFORE UPDATE ON grade_revision BEGIN SELECT RAISE(ABORT,'append-only'); END;
CREATE TRIGGER grade_revision_d BEFORE DELETE ON grade_revision BEGIN SELECT RAISE(ABORT,'append-only'); END;
-- Taught events matter: recall right after teaching is not independent recall.
CREATE TABLE intervention (intervention_id TEXT PRIMARY KEY, competency_id TEXT NOT NULL REFERENCES competency, session_id TEXT REFERENCES session, method TEXT NOT NULL, rationale TEXT NOT NULL, trigger_id TEXT, seconds INTEGER, at TEXT NOT NULL) STRICT;
CREATE TABLE mastery_event (competency_id TEXT NOT NULL REFERENCES competency, at TEXT NOT NULL, level INTEGER NOT NULL CHECK (level BETWEEN 0 AND 5), policy_version TEXT NOT NULL, because_json TEXT NOT NULL CHECK (json_valid(because_json)), PRIMARY KEY (competency_id, at)) STRICT;
CREATE TRIGGER mastery_event_u BEFORE UPDATE ON mastery_event BEGIN SELECT RAISE(ABORT,'append-only'); END;
CREATE TRIGGER mastery_event_d BEFORE DELETE ON mastery_event BEGIN SELECT RAISE(ABORT,'append-only'); END;
-- FSRS schedules recall ITEMS. Competencies use a fixed ladder of delayed checks. Never both on one row.
CREATE TABLE review_schedule (
  schedule_id TEXT PRIMARY KEY, item_id TEXT UNIQUE REFERENCES item, competency_id TEXT UNIQUE REFERENCES competency,
  scheduler TEXT NOT NULL CHECK (scheduler IN ('fsrs6','ladder')), state_json TEXT NOT NULL CHECK (json_valid(state_json)), due_at TEXT NOT NULL,
  CHECK ((scheduler='fsrs6' AND item_id IS NOT NULL AND competency_id IS NULL) OR (scheduler='ladder' AND competency_id IS NOT NULL AND item_id IS NULL))
) STRICT;
CREATE TABLE misconception (
  misconception_id TEXT PRIMARY KEY, statement TEXT NOT NULL, why_wrong TEXT NOT NULL, correction TEXT NOT NULL, root_hypothesis TEXT,
  status TEXT NOT NULL CHECK (status IN ('suspected','confirmed','corrected','relapsed','rejected')), created_at TEXT NOT NULL
) STRICT;
CREATE TABLE misconception_occurrence (misconception_id TEXT NOT NULL REFERENCES misconception, attempt_id TEXT NOT NULL REFERENCES attempt, competency_id TEXT NOT NULL REFERENCES competency, PRIMARY KEY (misconception_id, attempt_id)) STRICT;

-- Fair comparison of two ways to learn (docs/13 section 9). What is decided at the start, and each assignment, never changes.
CREATE TABLE trial (
  trial_id TEXT PRIMARY KEY, question TEXT NOT NULL, design_json TEXT NOT NULL CHECK (json_valid(design_json)),   -- the two methods, the number of pairs and of questions, the days until the test
  created_at TEXT NOT NULL, closed_at TEXT, close_reason TEXT, CHECK ((closed_at IS NULL) = (close_reason IS NULL))
) STRICT;
CREATE UNIQUE INDEX one_open_trial ON trial((1)) WHERE closed_at IS NULL;
CREATE TRIGGER trial_u BEFORE UPDATE ON trial WHEN OLD.closed_at IS NOT NULL OR NEW.trial_id<>OLD.trial_id OR NEW.question<>OLD.question OR NEW.design_json<>OLD.design_json OR NEW.created_at<>OLD.created_at
  BEGIN SELECT RAISE(ABORT,'the design of a trial is fixed'); END;
CREATE TRIGGER trial_d BEFORE DELETE ON trial BEGIN SELECT RAISE(ABORT,'append-only'); END;
CREATE TABLE trial_skill (
  trial_id TEXT NOT NULL REFERENCES trial, pair INTEGER NOT NULL CHECK (pair>0), competency_id TEXT NOT NULL REFERENCES competency, method TEXT NOT NULL,   -- method: chosen at random by the application
  level INTEGER, why TEXT NOT NULL, at TEXT NOT NULL, PRIMARY KEY (trial_id, competency_id), UNIQUE (trial_id, pair, method)
) STRICT;
CREATE TRIGGER trial_skill_u BEFORE UPDATE ON trial_skill BEGIN SELECT RAISE(ABORT,'an assignment is fixed'); END;
CREATE TRIGGER trial_skill_d BEFORE DELETE ON trial_skill BEGIN SELECT RAISE(ABORT,'an assignment is fixed'); END;
CREATE TABLE trial_grade (                              -- a row without criteria waits for a grader that does not know the method
  code TEXT PRIMARY KEY, trial_id TEXT NOT NULL REFERENCES trial, attempt_id TEXT NOT NULL REFERENCES attempt, criteria_json TEXT CHECK (criteria_json IS NULL OR json_valid(criteria_json)),
  grader_model TEXT, at TEXT, UNIQUE (trial_id, attempt_id), CHECK ((criteria_json IS NULL) = (at IS NULL) AND (criteria_json IS NULL) = (grader_model IS NULL))
) STRICT;
CREATE TRIGGER trial_grade_u BEFORE UPDATE ON trial_grade WHEN OLD.criteria_json IS NOT NULL OR NEW.code<>OLD.code OR NEW.trial_id<>OLD.trial_id OR NEW.attempt_id<>OLD.attempt_id
  BEGIN SELECT RAISE(ABORT,'a blind grade is fixed'); END;
CREATE TRIGGER trial_grade_d BEFORE DELETE ON trial_grade BEGIN SELECT RAISE(ABORT,'append-only'); END;

-- ===== CURRENCY (owner: currency) =====
CREATE TABLE change_event (
  change_id TEXT PRIMARY KEY, doc_id TEXT NOT NULL REFERENCES document, from_rev TEXT REFERENCES revision, to_rev TEXT NOT NULL REFERENCES revision,
  section TEXT, tier TEXT NOT NULL CHECK (tier IN ('cosmetic','prose','signal','added','removed','moved')),   -- deterministic
  class TEXT CHECK (class IN ('clarified','expanded','modified','deprecated','superseded','contradicted','withdrawn','uncertain')), -- interpreted
  class_basis TEXT CHECK (class_basis IN ('llm','human')), effective_version TEXT,
  release_key TEXT NOT NULL, created_at TEXT NOT NULL   -- groups all sections of one release, e.g. pkg:pypi/httpx@0.28.0, or the new rev_id
) STRICT;
CREATE TABLE claim_impact (
  change_id TEXT NOT NULL REFERENCES change_event, claim_id TEXT NOT NULL REFERENCES claim,
  verdict TEXT NOT NULL CHECK (verdict IN ('candidate','unaffected','affected','uncertain')), basis TEXT NOT NULL CHECK (basis IN ('rule','llm','human')),
  rationale TEXT NOT NULL, decided_by TEXT NOT NULL, model TEXT, decided_at TEXT NOT NULL, PRIMARY KEY (change_id, claim_id, basis, decided_at)
) STRICT;                                               -- append-only: a human verdict is added beside the model's proposal
CREATE TRIGGER claim_impact_u BEFORE UPDATE ON claim_impact BEGIN SELECT RAISE(ABORT,'append-only'); END;
CREATE TRIGGER claim_impact_d BEFORE DELETE ON claim_impact BEGIN SELECT RAISE(ABORT,'append-only'); END;
CREATE TABLE reassessment (
  reassessment_id TEXT PRIMARY KEY, competency_id TEXT NOT NULL REFERENCES competency,
  reason TEXT NOT NULL CHECK (reason IN ('external_change','forgotten','relapse','item_obsolete')), change_id TEXT REFERENCES change_event,
  release_key TEXT, target_version TEXT,                -- the check must use an item and an attempt for this version
  urgency TEXT NOT NULL CHECK (urgency IN ('now','before_migration','when_relevant')),
  status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open','satisfied','waived')), satisfied_by TEXT REFERENCES attempt(attempt_id),
  decided_by TEXT, decided_at TEXT, waive_reason TEXT, created_at TEXT NOT NULL,
  CHECK (status<>'satisfied' OR satisfied_by IS NOT NULL), CHECK (status<>'waived' OR (decided_by IS NOT NULL AND waive_reason IS NOT NULL))
) STRICT;
CREATE UNIQUE INDEX one_open_reassessment ON reassessment(competency_id, reason, COALESCE(release_key,'')) WHERE status='open';

-- ===== PROJECT (owner: project; read-only view of repositories) =====
CREATE TABLE project (project_id TEXT PRIMARY KEY, name TEXT NOT NULL, root_ref TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1, scanned_at TEXT) STRICT;
CREATE TABLE project_dependency (project_id TEXT NOT NULL REFERENCES project, subject TEXT NOT NULL, version TEXT NOT NULL, source_file TEXT NOT NULL, PRIMARY KEY (project_id, subject)) STRICT;

-- Published pages (optional Notion export; allow-list only).
CREATE TABLE publication (page_id TEXT NOT NULL, target TEXT NOT NULL, external_id TEXT NOT NULL, payload_sha256 TEXT NOT NULL, at TEXT NOT NULL, PRIMARY KEY (page_id, target)) STRICT;

-- ===== READ MODELS =====
CREATE VIEW attempt_effective AS
  SELECT a.*, COALESCE((SELECT g.outcome FROM grade_revision g WHERE g.attempt_id=a.attempt_id ORDER BY g.at DESC LIMIT 1), a.outcome) AS final_outcome,
    COALESCE((SELECT g.error_kind FROM grade_revision g WHERE g.attempt_id=a.attempt_id AND g.error_kind IS NOT NULL ORDER BY g.at DESC LIMIT 1), a.error_kind) AS final_error_kind,
    (a.grader IN ('key','tests','human') OR COALESCE((SELECT g.basis IN ('human','tests') FROM grade_revision g WHERE g.attempt_id=a.attempt_id ORDER BY g.at DESC LIMIT 1), 0)) AS objective_grade
  FROM attempt a;
-- One verdict per change and claim: human before llm before rule, then the latest.
CREATE VIEW claim_impact_effective AS
  SELECT * FROM (SELECT i.*, ROW_NUMBER() OVER (PARTITION BY change_id, claim_id ORDER BY CASE basis WHEN 'human' THEN 0 WHEN 'llm' THEN 1 ELSE 2 END, decided_at DESC) AS rn FROM claim_impact i) WHERE rn=1;
-- A reassessment closes only with an observed, independent, correct, non-MCQ answer for the same competency. Code also checks the version range.
CREATE TRIGGER reassessment_close BEFORE UPDATE OF status, satisfied_by ON reassessment WHEN NEW.status='satisfied' AND NOT EXISTS (
  SELECT 1 FROM attempt_effective a JOIN item i USING(item_id) WHERE a.attempt_id=NEW.satisfied_by AND i.competency_id=NEW.competency_id AND i.form<>'mcq'
    AND a.final_outcome='correct' AND a.assistance='independent' AND a.assistance_basis='observed' AND (NEW.target_version IS NULL OR a.subject_version IS NOT NULL))
  BEGIN SELECT RAISE(ABORT,'needs an observed independent correct answer for this competency and version'); END;
CREATE VIEW claim_monitoring AS        -- is at least one evidence document of the claim checked on schedule?
  SELECT cl.claim_id, MAX(CASE WHEN (d.refresh_policy='weekly' AND julianday('now')-julianday(d.last_checked_at)<=8) OR (d.refresh_policy='monthly' AND julianday('now')-julianday(d.last_checked_at)<=32) THEN 1 ELSE 0 END) AS monitored,
    MAX(d.last_checked_at) AS last_checked_at
  FROM claim cl LEFT JOIN claim_evidence e USING(claim_id) LEFT JOIN revision v USING(rev_id) LEFT JOIN document d USING(doc_id) GROUP BY cl.claim_id;
CREATE VIEW competency_status AS      -- separate dimensions; no combined score
  SELECT c.competency_id, c.statement, c.target_level,
    (SELECT level FROM mastery_event m WHERE m.competency_id=c.competency_id ORDER BY at DESC LIMIT 1) AS demonstrated_level,
    (SELECT MAX(level) FROM mastery_event m WHERE m.competency_id=c.competency_id) AS highest_level,
    (SELECT MIN(due_at) FROM review_schedule r WHERE r.competency_id=c.competency_id OR r.item_id IN (SELECT item_id FROM item WHERE competency_id=c.competency_id)) AS review_due_at,
    (SELECT MAX(a.at) FROM attempt_effective a JOIN item i USING(item_id) WHERE i.competency_id=c.competency_id AND a.final_outcome='correct' AND a.assistance='independent' AND a.assistance_basis='observed') AS last_independent_success_at,
    (SELECT COUNT(*) FROM attempt_effective a JOIN item i USING(item_id) WHERE i.competency_id=c.competency_id AND a.final_outcome<>'void' AND a.assistance='independent' AND a.assistance_basis='observed') AS independent_evidence_n,
    (SELECT MIN(m.last_checked_at) FROM competency_claim cc JOIN claim_monitoring m USING(claim_id) WHERE cc.competency_id=c.competency_id AND cc.role='required') AS oldest_check_at,
    CASE WHEN NOT EXISTS (SELECT 1 FROM attempt a JOIN item i USING(item_id) WHERE i.competency_id=c.competency_id) THEN 'never_assessed'
         WHEN EXISTS (SELECT 1 FROM reassessment r WHERE r.competency_id=c.competency_id AND r.status='open' AND r.reason='external_change') THEN 'needs_recheck'
         WHEN NOT EXISTS (SELECT 1 FROM competency_claim cc WHERE cc.competency_id=c.competency_id AND cc.role='required')
           OR EXISTS (SELECT 1 FROM competency_claim cc JOIN claim_monitoring m USING(claim_id) WHERE cc.competency_id=c.competency_id AND cc.role='required' AND m.monitored=0) THEN 'not_monitored'
         ELSE 'no_known_change' END AS currency   -- 'no_known_change' is not a proof that the knowledge is current
  FROM competency c WHERE c.active=1;
