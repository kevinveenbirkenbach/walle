CREATE TABLE metadata (phash INTEGER PRIMARY KEY, path TEXT);
CREATE INDEX metadata_parent ON metadata(parent_hash(path));
INSERT INTO metadata (path) VALUES ('notes/Quillon Testmann.md');
WITH RECURSIVE row (number) AS (SELECT 1 UNION ALL SELECT number + 1 FROM row WHERE number < 100)
INSERT INTO metadata (path) SELECT printf('notes/%.*c%d', 500, 'x', number) FROM row;
