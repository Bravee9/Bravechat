# 02 — Cấu trúc bảng và phân vùng

Đơn vị tổ chức quan trọng nhất là **tin nhắn trong một channel và một khoảng thời gian**. Discord không gom toàn bộ lịch sử của một channel vào một partition kéo dài vô hạn.

## Schema rút gọn

Schema này xuất hiện trong cả hai bài sau khi thêm bucket. Đây là bản tối giản, không phải toàn bộ schema production:

```sql
CREATE TABLE messages (
    channel_id bigint,
    bucket int,
    message_id bigint,
    author_id bigint,
    content text,
    PRIMARY KEY ((channel_id, bucket), message_id)
) WITH CLUSTERING ORDER BY (message_id DESC);
```

| Thành phần | Vai trò |
|---|---|
| `channel_id` | Kênh chứa tin nhắn |
| `bucket` | Khoảng thời gian cố định chứa tin nhắn |
| `(channel_id, bucket)` | Partition key: xác định nhóm dữ liệu được phân phối và nhân bản cùng nhau |
| `message_id` | Clustering key: định danh tin trong partition và quyết định thứ tự |
| `author_id`, `content` | Dữ liệu của tin nhắn; bảng thực tế có thêm các cột khác |

Trong `PRIMARY KEY`, cặp ngoặc trong rất quan trọng: `((channel_id, bucket), message_id)` có partition key gồm **hai cột**, còn `message_id` là clustering key.

## Vì sao dùng message_id thay created_at?

Hai tin nhắn có thể có cùng thời điểm tạo. Discord sử dụng Snowflake ID có thể sắp theo thời gian, nên dùng `message_id` vừa định danh được tin nhắn vừa phục vụ truy vấn theo thứ tự thời gian.

`DESC` đặt tin nhắn có ID lớn hơn trước, phù hợp thao tác thường gặp: mở kênh và lấy các tin mới nhất. Không cần sắp xếp lại toàn bộ lịch sử sau mỗi lần đọc.

## Vì sao phải thêm bucket?

Thiết kế đầu tiên dùng:

```sql
PRIMARY KEY (channel_id, message_id)
```

Toàn bộ lịch sử một channel khi đó nằm trong một partition. Channel sống nhiều năm sẽ tạo partition ngày càng lớn; dữ liệu bên trong partition ấy không thể được chia đều chỉ bằng cách thêm node.

Trong quá trình import, Discord thấy cảnh báo partition vượt 100 MB. Bài 2017 cho biết partition lớn gây áp lực GC khi compaction và mở rộng cụm. Mặc dù bài nhắc khả năng hỗ trợ partition 2 GB, đó không phải kích thước vận hành mà Discord muốn nhắm đến.

Discord khảo sát các channel lớn và chọn bucket khoảng **10 ngày** để giữ partition dưới khoảng **100 MB** với dữ liệu khi đó. Đây là lựa chọn dựa trên workload năm 2017, không phải giới hạn bất biến. Bài 2023 chỉ xác nhận bucket là cửa sổ thời gian cố định, không nêu lại độ dài 10 ngày.

## Tính bucket từ Snowflake

Đoạn sau diễn giải lại phép tính trong bài 2017, sửa tên biến không nhất quán và dùng phép chia số nguyên:

```python
DISCORD_EPOCH_MS = 1420070400000
BUCKET_SIZE_MS = 10 * 24 * 60 * 60 * 1000

def bucket_from_message_id(message_id: int) -> int:
    elapsed_ms = message_id >> 22
    return elapsed_ms // BUCKET_SIZE_MS

def bucket_from_unix_ms(timestamp_ms: int) -> int:
    elapsed_ms = timestamp_ms - DISCORD_EPOCH_MS
    return elapsed_ms // BUCKET_SIZE_MS
```

Bucket là chỉ số cửa sổ tính từ Discord epoch, không phải ngày trong tháng. Đoạn mã gốc có chú thích “seconds”, nhưng phép tính sử dụng đơn vị mili giây; đồng thời tham số `snowflake` và biến `snowflake_id` bị dùng không nhất quán. Ví dụ trên làm rõ hai điểm đó.

## Phân phối và nhân bản dữ liệu

Một partition được ánh xạ đến các replica node theo partition key. Bài 2017 nêu replication factor 3; bài 2023 cũng mô tả dữ liệu của một cặp channel/bucket được nhân bản trên ba node, hoặc theo hệ số cấu hình.

Ví dụ khái niệm, không phải dữ liệu production:

```text
channel A, bucket 100 → một partition → một nhóm replica
channel A, bucket 101 → partition khác → có thể sang nhóm replica khác
channel B, bucket 100 → partition khác → có thể sang nhóm replica khác
```

Bucket giúp chia lịch sử dài thành nhiều partition. Nó **không bảo đảm** loại bỏ điểm nóng: hàng nghìn người cùng đọc bucket hiện tại vẫn có thể tập trung tải lên cùng nhóm replica.

Nguồn: [2017, Data Modeling; 2023, Our Cassandra Troubles](NGUON.md).
