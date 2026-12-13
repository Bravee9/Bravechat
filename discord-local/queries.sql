-- Open data/discord.sqlite3 with a SQLite client.
-- Names use SQL parameters; bind IDs in your client or replace with integer IDs.

-- Channels in a server.
SELECT channel_id, name FROM channels
WHERE server_id = :server_id;

-- Latest page; SQLite can traverse buckets using the composite primary key.
SELECT message_id, author_id, content,
       (message_id >> 22) + 1420070400000 AS created_at_ms
FROM messages
WHERE channel_id = :channel_id
ORDER BY bucket DESC, message_id DESC
LIMIT 50;

-- Older page, with a Snowflake cursor.
SELECT message_id, author_id, content
FROM messages
WHERE channel_id = :channel_id
  AND (bucket, message_id) < ((:before_id >> 22) / 864000000, :before_id)
ORDER BY bucket DESC, message_id DESC
LIMIT 50;

-- Exact row lookup when channel and message ID are known.
SELECT * FROM messages
WHERE channel_id = :channel_id
  AND bucket = (:message_id >> 22) / 864000000
  AND message_id = :message_id;

-- Author lookup requires messages_by_author secondary index for efficiency.
SELECT channel_id, message_id, content FROM messages
WHERE author_id = :account_id
ORDER BY message_id DESC
LIMIT 50;

-- Inspect planned server distribution without scanning 100M messages.
SELECT activity_tier, COUNT(*) AS servers, SUM(planned_messages) AS messages
FROM servers GROUP BY activity_tier;

-- Full count: can take time on a large file.
SELECT COUNT(*) AS actual_messages FROM messages;
