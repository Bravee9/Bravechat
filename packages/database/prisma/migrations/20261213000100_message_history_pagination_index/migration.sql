-- Match the existing history query: channel + nondeleted + timestamp/id cursor.
-- No authorization, visibility, ownership, or soft-delete semantics are changed.
CREATE INDEX "messages_channel_id_is_deleted_created_at_id_idx"
    ON "messages" ("channel_id", "is_deleted", "created_at", "id");
DROP INDEX "messages_channel_id_created_at_idx";
