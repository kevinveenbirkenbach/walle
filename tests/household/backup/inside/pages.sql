CREATE TABLE t (n TEXT);
WITH RECURSIVE row (number) AS (SELECT 1 UNION ALL SELECT number + 1 FROM row WHERE number < 40)
INSERT INTO t SELECT printf('%.*c', 900, 'x') FROM row;
