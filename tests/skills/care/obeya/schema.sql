CREATE TABLE sessions (id TEXT PRIMARY KEY, source TEXT, chat_type TEXT, chat_id TEXT, user_id TEXT);
CREATE TABLE messages (
    session_id TEXT,
    role TEXT,
    content TEXT,
    timestamp REAL,
    display_kind TEXT,
    platform_message_id TEXT,
    finish_reason TEXT,
    _compressed_summary INTEGER
);
INSERT INTO sessions VALUES
('chat', 'matrix', 'dm', '!secret:example.org', '@operator:example.org'),
('copy', 'matrix', 'dm', '!secret:example.org', '@operator:example.org'),
('guest', 'matrix', 'dm', '!guest:example.org', '@zebrastein:example.org'),
('room', 'matrix', 'group', '!room:example.org', '@zebrastein:example.org'),
('timer', 'matrix', 'group', '!secret:example.org', 'system:cron'),
('run', 'cron', 'dm', NULL, NULL),
('helper', 'subagent', 'dm', NULL, '@operator:example.org');
