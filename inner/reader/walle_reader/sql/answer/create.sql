create table if not exists answer (
    commit_id text, base text, purpose text, name text, reader text,
    writers text, findings text, stops integer, counts integer,
    primary key (commit_id, base, purpose)
)
