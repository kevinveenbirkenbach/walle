CREATE TABLE sessions (id TEXT, source TEXT);
CREATE TABLE messages (id INTEGER, session_id TEXT, role TEXT, content TEXT, timestamp REAL);
INSERT INTO sessions (id, source) VALUES ('a', 'api_server'), ('m', 'matrix');
INSERT INTO messages (id, session_id, role, content, timestamp)
VALUES
(1, 'a', 'user', 'Hallo walle, hier ist Robots. Brief stimmen', 50),
(2, 'm', 'user', 'Hallo walle, hier ist Robots. Brief stimmen', 150),
(3, 'a', 'assistant', 'Hallo walle, hier ist Robots. Brief stimmen', 150),
(4, 'a', 'user', 'Hallo walle, hier ist Robots. Brief stimmen', 200);
