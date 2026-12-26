select s.source, coalesce(s.display_name, s.user_id, s.chat_id, ''), count(*)
from messages m
join sessions s on s.id = m.session_id
where s.source in ('matrix', 'api_server')
and m.role = 'assistant' and length(m.content) > 0 and m.tool_calls is null
and m.timestamp >= ? and m.timestamp < ?
group by 1, 2
order by 3 desc
