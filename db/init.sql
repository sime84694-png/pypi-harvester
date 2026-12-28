CREATE TABLE packages (
  name TEXT PRIMARY KEY,
  version TEXT,
  summary TEXT,
  author TEXT,
  requires_python TEXT,
  status TEXT NOT NULL,
  first_seen TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE files (
  sha256 TEXT PRIMARY KEY,
  package TEXT NOT NULL,
  filename TEXT NOT NULL,
  size_bytes BIGINT,
  first_seen TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Detektor typosquattinga (isto kao db/migrations/002_typosquat.sql, koja služi za već postojeće baze)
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
