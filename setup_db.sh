#!/bin/bash
mkdir -p ~/.tokencraft
sqlite3 ~/.tokencraft/telemetry.db << 'SQL'
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY,
    timestamp REAL,
    event_type TEXT,
    prompt_tokens INTEGER,
    completion_tokens INTEGER,
    cpu_usage REAL
);
INSERT INTO events (timestamp, event_type, prompt_tokens, completion_tokens, cpu_usage) 
VALUES (strftime('%s','now'), 'info', 10, 20, 5.5);
INSERT INTO events (timestamp, event_type, prompt_tokens, completion_tokens, cpu_usage) 
VALUES (strftime('%s','now'), 'info', 15, 25, 4.2);
SQL
echo "Database initialized successfully at ~/.tokencraft/telemetry.db"
