CREATE TABLE sessions (id TEXT PRIMARY KEY, source TEXT, title TEXT, chat_id TEXT, user_id TEXT);
CREATE TABLE messages (
  id INTEGER PRIMARY KEY,
  session_id TEXT,
  role TEXT,
  content TEXT,
  timestamp REAL,
  display_kind TEXT
);
INSERT INTO sessions VALUES
  ('chat', 'matrix', 'Chat', '!room:example.org', '@operator:example.org'),
  ('guest', 'matrix', 'Chat', '!room:example.org', '@guest:example.org'),
  ('run', 'cron', 'Water the plants · Dec 28 05:10', NULL, NULL);
