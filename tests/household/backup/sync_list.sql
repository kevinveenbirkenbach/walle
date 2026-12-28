CREATE TABLE metadata (path TEXT);
CREATE INDEX metadata_parent ON metadata(parent_hash(path));
INSERT INTO metadata VALUES ('notes/Quillon Testmann.md');
WITH RECURSIVE row (number) AS (SELECT 1 UNION ALL SELECT number + 1 FROM row WHERE number < 100)
INSERT INTO metadata SELECT printf('notes/%.*c%d', 500, 'x', number) FROM row;
