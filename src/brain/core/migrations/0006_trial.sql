UPDATE meta SET value='6' WHERE key='schema_version';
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
