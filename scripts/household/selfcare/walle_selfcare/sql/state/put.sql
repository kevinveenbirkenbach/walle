INSERT INTO state (name, value) VALUES (?, ?) ON CONFLICT (name)
DO UPDATE SET value = excluded.value WHERE value <> excluded.value
