SELECT DISTINCT
    s.chat_type,
    m.role,
    s.chat_id,
    m.timestamp
FROM messages AS m
INNER JOIN sessions AS s ON m.session_id = s.id
WHERE
    s.source = 'matrix'
    AND m.timestamp >= :since
    AND m.timestamp < :until
    AND m._compressed_summary = 0
    AND (
        (s.chat_type = 'dm' AND s.user_id = :operator)
        OR (s.chat_type = 'group' AND s.user_id NOT LIKE 'system:%')
    )
    AND (
        (
            m.role = 'user'
            AND (m.display_kind = 'steer' OR (m.display_kind IS NULL AND m.platform_message_id IS NOT NULL))
        )
        OR (
            m.role = 'assistant'
            AND m.finish_reason = 'stop'
            AND m.display_kind IS NULL
            AND TRIM(m.content) NOT IN ('', '[SILENT]')
        )
    )
