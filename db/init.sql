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
