SELECT m.timestamp, m.content
FROM messages m
JOIN sessions s ON s.id = m.session_id
WHERE s.source = 'matrix' AND s.chat_id = ? AND s.user_id = ?
AND m.role = 'user' AND m.timestamp >= ? AND m.content IS NOT NULL
AND coalesce(m.display_kind, '') <> 'internal_notification'
ORDER BY m.timestamp
