PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS metadata (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
) WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS accounts (
    account_id INTEGER PRIMARY KEY,
    username TEXT NOT NULL UNIQUE,
    activity_tier TEXT NOT NULL CHECK(activity_tier IN ('heavy','regular','light'))
);

CREATE TABLE IF NOT EXISTS servers (
    server_id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    activity_tier TEXT NOT NULL,
    planned_messages INTEGER NOT NULL CHECK(planned_messages >= 0)
);

CREATE TABLE IF NOT EXISTS channels (
    channel_id INTEGER PRIMARY KEY,
    server_id INTEGER NOT NULL REFERENCES servers(server_id),
    name TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS channels_by_server ON channels(server_id, channel_id);

CREATE TABLE IF NOT EXISTS messages (
    channel_id INTEGER NOT NULL REFERENCES channels(channel_id),
    bucket INTEGER NOT NULL,
    message_id INTEGER NOT NULL,
    author_id INTEGER NOT NULL REFERENCES accounts(account_id),
    content TEXT NOT NULL,
    edited_at_ms INTEGER,
    PRIMARY KEY (channel_id, bucket, message_id)
) WITHOUT ROWID;

-- Secondary author index is built after loading, to avoid random index writes.
-- CREATE INDEX messages_by_author ON messages(author_id, channel_id, bucket, message_id);
