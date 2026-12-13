-- Distributed target schema, not the engine used by the local SQLite file.
-- Single-node test: RF=1. A real RF=3 deployment requires separate nodes/disks.
CREATE KEYSPACE IF NOT EXISTS discord_lab
WITH replication = {'class': 'NetworkTopologyStrategy', 'replication_factor': 1};
USE discord_lab;

CREATE TABLE IF NOT EXISTS accounts (
    account_id bigint PRIMARY KEY, username text, activity_tier text
);
CREATE TABLE IF NOT EXISTS servers (
    server_id bigint PRIMARY KEY, name text, activity_tier text
);
CREATE TABLE IF NOT EXISTS channels_by_server (
    server_id bigint, channel_id bigint, name text,
    PRIMARY KEY (server_id, channel_id)
);
CREATE TABLE IF NOT EXISTS messages (
    channel_id bigint, bucket int, message_id bigint,
    author_id bigint, content text, edited_at_ms bigint,
    PRIMARY KEY ((channel_id, bucket), message_id)
) WITH CLUSTERING ORDER BY (message_id DESC);

-- Alternate query path; application must maintain this projection.
CREATE TABLE IF NOT EXISTS messages_by_author (
    author_id bigint, bucket int, message_id bigint,
    channel_id bigint, content text,
    PRIMARY KEY ((author_id, bucket), message_id)
) WITH CLUSTERING ORDER BY (message_id DESC);
