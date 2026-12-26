SELECT m.id
FROM messages AS m
INNER JOIN sessions AS s ON m.session_id = s.id
WHERE
    s.source = 'api_server'
    AND m.role = 'user'
    AND m.timestamp >= :since
    AND m.content LIKE 'Hallo walle, hier ist Robots%'
    AND INSTR(m.content, :name) > 0
ORDER BY m.id
LIMIT 1
