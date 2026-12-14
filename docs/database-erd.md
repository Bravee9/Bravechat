# Sơ đồ quan hệ database Bravechat

Sơ đồ được trích từ foreign key và cột thực tế của PostgreSQL local. Có 21 bảng nghiệp vụ; không cần nhập đủ 100 triệu tin để vẽ schema. Các bảng kỹ thuật `_prisma_migrations`, `lab_import_runs` và `lab_seed_runs` không được vẽ.

Mở [schema SQL](database-schema.sql) để nhập cấu trúc vào công cụ thiết kế database. File chỉ chứa cấu trúc, không chứa user, tin nhắn hay thông tin đăng nhập.

## Sơ đồ tổng quan

```mermaid
erDiagram
    users ||--o{ server_members : tham_gia
    servers ||--o{ server_members : co_thanh_vien
    servers ||--o{ channels : chua
    channels ||--o{ messages : chua
    users ||--o{ messages : viet
    servers ||--o{ roles : dinh_nghia
    server_members ||--o{ member_roles : duoc_gan
    roles ||--o{ member_roles : gan_cho
```

## Các bảng và cột thực tế

```mermaid
erDiagram
    attachments {
        text id PK "required"
        text message_id FK "required"
        varchar filename "required"
        varchar content_type "required"
        int4 size "required"
        text r2_key "required"
        int4 width "nullable"
        int4 height "nullable"
        float8 duration "nullable"
        AttachmentType type "required"
        timestamp created_at "required"
    }
    audit_logs {
        text id PK "required"
        text server_id FK "required"
        text actor_id FK "required"
        varchar action "required"
        varchar target_type "required"
        text target_id "nullable"
        varchar detail "nullable"
        timestamp created_at "required"
    }
    channel_categories {
        text id PK "required"
        text server_id FK "required"
        varchar name "required"
        int4 position "required"
        timestamp created_at "required"
    }
    channel_read_states {
        text user_id PK,FK "required"
        text channel_id PK,FK "required"
        timestamp last_read_at "required"
    }
    channel_role_permissions {
        text channel_id PK,FK "required"
        text role_id PK,FK "required"
        bool can_view "required"
        bool can_send "required"
    }
    channels {
        text id PK "required"
        text server_id FK "required"
        text category_id FK "nullable"
        varchar name "required"
        ChannelType type "required"
        varchar topic "nullable"
        int4 position "required"
        bool is_nsfw "required"
        int4 slow_mode_delay "required"
        int4 bitrate "nullable"
        int4 user_limit "nullable"
        text last_message_id "nullable"
        timestamp created_at "required"
        timestamp updated_at "required"
        int4 voice_epoch "required"
        bool is_private "required"
    }
    direct_message_reactions {
        text id PK "required"
        text message_id FK "required"
        text user_id FK "required"
        varchar emoji "required"
    }
    direct_messages {
        text id PK "required"
        text sender_id FK "required"
        text receiver_id FK "required"
        text content "nullable"
        bool is_read "required"
        bool is_deleted "required"
        text r2_key "nullable"
        timestamp created_at "required"
        timestamp updated_at "required"
        text nonce "nullable"
        text reply_to_id FK "nullable"
        bool is_edited "required"
        timestamp edited_at "nullable"
    }
    friendships {
        text id PK "required"
        text user_id FK "required"
        text friend_id FK "required"
        FriendshipStatus status "required"
        timestamp created_at "required"
        timestamp updated_at "required"
    }
    member_roles {
        text member_id PK,FK "required"
        text role_id PK,FK "required"
    }
    message_embeds {
        text id PK "required"
        text message_id FK "required"
        varchar title "nullable"
        varchar description "nullable"
        text url "nullable"
        int4 color "nullable"
        text image_url "nullable"
        text thumbnail_url "nullable"
        varchar author_name "nullable"
        text author_url "nullable"
        varchar footer "nullable"
        timestamp created_at "required"
    }
    message_reactions {
        text id PK "required"
        text message_id FK "required"
        text user_id FK "required"
        varchar emoji "required"
        timestamp created_at "required"
    }
    messages {
        text id PK "required"
        text channel_id FK "required"
        text author_id FK "required"
        text content "nullable"
        MessageType type "required"
        bool is_pinned "required"
        bool is_edited "required"
        bool is_deleted "required"
        text reply_to_id FK "nullable"
        text nonce "nullable"
        timestamp created_at "required"
        timestamp updated_at "required"
        timestamp edited_at "nullable"
        timestamp deleted_at "nullable"
    }
    password_reset_tokens {
        text id PK "required"
        text user_id FK "required"
        varchar token_hash "required"
        timestamp expires_at "required"
        timestamp used_at "nullable"
        timestamp created_at "required"
    }
    refresh_tokens {
        text id PK "required"
        text user_id FK "required"
        varchar token "required"
        timestamp expires_at "required"
        bool is_revoked "required"
        varchar user_agent "nullable"
        varchar ip_address "nullable"
        timestamp created_at "required"
    }
    roles {
        text id PK "required"
        text server_id FK "required"
        varchar name "required"
        int4 color "required"
        int4 position "required"
        int8 permissions "required"
        bool is_hoisted "required"
        bool is_mentionable "required"
        bool is_managed "required"
        timestamp created_at "required"
    }
    server_invites {
        text id PK "required"
        varchar code "required"
        text server_id FK "required"
        text channel_id "nullable"
        text creator_id "required"
        int4 max_uses "nullable"
        int4 uses "required"
        timestamp expires_at "nullable"
        bool is_temporary "required"
        timestamp created_at "required"
    }
    server_members {
        text id PK "required"
        text user_id FK "required"
        text server_id FK "required"
        varchar nickname "nullable"
        timestamp joined_at "required"
        bool is_owner "required"
        bool is_muted "required"
        bool is_deafened "required"
        bool is_banned "required"
        text ban_reason "nullable"
    }
    servers {
        text id PK "required"
        varchar name "required"
        varchar description "nullable"
        text icon_key "nullable"
        text banner_key "nullable"
        text splash_key "nullable"
        bool is_public "required"
        VerificationLevel verification_level "required"
        text owner_id FK "required"
        timestamp created_at "required"
        timestamp updated_at "required"
        varchar badge_color "nullable"
    }
    users {
        text id PK "required"
        varchar username "required"
        varchar discriminator "required"
        varchar email "required"
        text password_hash "required"
        text avatar_key "nullable"
        text banner_key "nullable"
        varchar display_name "nullable"
        varchar bio "nullable"
        UserStatus status "required"
        varchar custom_status "nullable"
        bool is_email_verified "required"
        bool is_bot "required"
        bool is_banned "required"
        text ban_reason "nullable"
        timestamp created_at "required"
        timestamp updated_at "required"
        timestamp last_seen_at "nullable"
    }
    voice_sessions {
        text channel_id PK,FK "required"
        text session_id PK,FK "required"
        int4 epoch PK "required"
    }
    channel_categories |o--o{ channels : "category_id"
    channels ||--o{ channel_read_states : "channel_id"
    channels ||--o{ channel_role_permissions : "channel_id"
    channels ||--o{ messages : "channel_id"
    channels ||--o{ voice_sessions : "channel_id"
    direct_messages ||--o{ direct_message_reactions : "message_id"
    direct_messages |o--o{ direct_messages : "reply_to_id"
    messages ||--o{ attachments : "message_id"
    messages ||--o{ message_embeds : "message_id"
    messages ||--o{ message_reactions : "message_id"
    messages |o--o{ messages : "reply_to_id"
    refresh_tokens ||--o{ voice_sessions : "session_id"
    roles ||--o{ channel_role_permissions : "role_id"
    roles ||--o{ member_roles : "role_id"
    server_members ||--o{ member_roles : "member_id"
    servers ||--o{ audit_logs : "server_id"
    servers ||--o{ channel_categories : "server_id"
    servers ||--o{ channels : "server_id"
    servers ||--o{ roles : "server_id"
    servers ||--o{ server_invites : "server_id"
    servers ||--o{ server_members : "server_id"
    users ||--o{ audit_logs : "actor_id"
    users ||--o{ channel_read_states : "user_id"
    users ||--o{ direct_message_reactions : "user_id"
    users ||--o{ direct_messages : "receiver_id"
    users ||--o{ direct_messages : "sender_id"
    users ||--o{ friendships : "friend_id"
    users ||--o{ friendships : "user_id"
    users ||--o{ message_reactions : "user_id"
    users ||--o{ messages : "author_id"
    users ||--o{ password_reset_tokens : "user_id"
    users ||--o{ refresh_tokens : "user_id"
    users ||--o{ server_members : "user_id"
    users ||--o{ servers : "owner_id"
```

Prisma Studio ở `http://127.0.0.1:5555` dùng để xem/sửa dữ liệu từng bảng. Tài liệu này là ERD tĩnh của schema hiện tại, không phải một màn hình ERD kéo thả trong Studio.
