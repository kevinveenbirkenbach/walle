CREATE TABLE executions (
  id INTEGER PRIMARY KEY,
  job_id TEXT,
  status TEXT,
  delivery_outcome TEXT,
  claimed_at TEXT,
  started_at TEXT,
  finished_at TEXT,
  error TEXT
)
