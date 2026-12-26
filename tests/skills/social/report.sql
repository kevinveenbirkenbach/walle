create table sessions (id, source, display_name, user_id, chat_id);
create table messages (session_id, role, content, tool_calls, timestamp);
insert into sessions values (1, 'matrix', null, 'id', null), (2, 'cli', 'c', null, null);
insert into messages values
(1, 'assistant', 'first second of the day', null, 1798239600),
(1, 'assistant', 'last second of the day', null, 1798325999),
(1, 'assistant', 'the next day', null, 1798326000),
(1, 'assistant', 'a tool call', '[]', 1798239600),
(1, 'assistant', '', null, 1798239600),
(1, 'user', 'a question', null, 1798239600),
(2, 'assistant', 'another source', null, 1798239600);
