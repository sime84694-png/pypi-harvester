-- Migracija za postojeću bazu: init.sql se izvršava samo na praznom volumenu pa se ovo pokreće ručno.
-- Idempotentno (IF NOT EXISTS): sigurno je pokrenuti više puta.

CREATE TABLE IF NOT EXISTS typosquat_findings (
  id          BIGSERIAL PRIMARY KEY,
  package     TEXT NOT NULL,        -- PEP 503 normalizirano ime provjerenog paketa
  similar_to  TEXT NOT NULL,        -- popularni paket (normalizirano ime)
  rule        TEXT NOT NULL CHECK (rule IN ('edit_distance', 'lookalike', 'affix')),
  score       SMALLINT NOT NULL CHECK (score BETWEEN 0 AND 100),
  explanation TEXT NOT NULL,
  detected_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (package, similar_to, rule)
);
CREATE INDEX IF NOT EXISTS typosquat_findings_score_idx ON typosquat_findings (score DESC);

-- Jedan redak za svaki provjereni paket (i čiste i sumnjive), da se vidi što je provjereno.
CREATE TABLE IF NOT EXISTS typosquat_checks (
  package    TEXT PRIMARY KEY,      -- PEP 503 normalizirano ime
  checked_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
