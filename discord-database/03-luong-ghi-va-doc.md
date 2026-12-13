# 03 — Luồng ghi và đọc tin nhắn

Schema được thiết kế theo truy vấn: xác định channel, xác định bucket rồi đọc một đoạn `message_id` đã có thứ tự. Đây là lý do partition key và clustering key ảnh hưởng trực tiếp đến hiệu năng.

## Luồng ghi trong Cassandra

Bài 2023 mô tả đường ghi theo mô hình:

```text
Ghi tin nhắn
  → append vào commit log
  → cập nhật memtable trong bộ nhớ
  → memtable được flush ra SSTable trên đĩa
  → compaction hợp nhất các SSTable về sau
```

Commit log hỗ trợ khôi phục dữ liệu chưa flush khi có sự cố. Việc ghi không phải luôn tìm và sửa trực tiếp một vị trí cũ trong file dữ liệu; cấu trúc này giúp Cassandra xử lý ghi hiệu quả.

Ở mức ứng dụng, tin nhắn cung cấp `channel_id`, `message_id`, bucket tính từ ID và các trường nội dung. Sau khi chuyển đổi năm 2022, data services nằm giữa API và ScyllaDB. Hai bài không cung cấp đầy đủ giao thức tạo ID, retry hay transaction của toàn bộ luồng gửi tin.

## Lấy các tin nhắn mới nhất

CQL minh họa cho một bucket:

```sql
SELECT message_id, author_id, content
FROM messages
WHERE channel_id = :channel_id
  AND bucket = :bucket
LIMIT 50;
```

`:channel_id` và `:bucket` ở đây là ký hiệu tham số để giải thích, không phải đoạn mã driver hoàn chỉnh.

Vì bảng đã có clustering order `message_id DESC`, kết quả trong partition đi từ ID lớn xuống nhỏ. Nếu bucket hiện tại chỉ có 15 tin và cần 50 tin, ứng dụng tiếp tục đọc bucket trước để lấy số còn thiếu.

Luồng khái niệm dựa trên bài 2017:

```text
1. Xác định bucket hiện tại.
2. Đọc tin trong partition (channel_id, bucket).
3. Nếu đủ số tin cần lấy: trả kết quả.
4. Nếu chưa đủ: lùi sang bucket trước và tiếp tục.
5. Dừng khi đủ tin hoặc đã đến giới hạn lịch sử của channel.
```

`channel_id` cũng là Snowflake, nên thời điểm tạo channel là giới hạn dưới hữu ích: tin nhắn của channel không thể có trước lúc channel được tạo.

## Phân trang lịch sử

Với con trỏ là một `message_id`, có thể đọc những tin cũ hơn trong cùng bucket bằng điều kiện trên clustering key:

```sql
SELECT message_id, author_id, content
FROM messages
WHERE channel_id = :channel_id
  AND bucket = :bucket
  AND message_id < :cursor_message_id
LIMIT 50;
```

Đây là ví dụ diễn giải cách dùng schema, không phải truy vấn production được bài viết công bố. Khi hết dữ liệu trong bucket, ứng dụng tiếp tục sang bucket cũ hơn. Cách này dùng vị trí theo khóa thay vì yêu cầu bỏ qua một lượng lớn hàng bằng offset.

Khi nhảy đến một tin cũ, ID cho biết bucket tương ứng. Ứng dụng có thể bắt đầu đọc quanh vị trí đó thay vì quét từ đầu lịch sử. Hai bài không mô tả chi tiết số tin lấy ở mỗi phía của con trỏ.

## Vì sao đọc có thể đắt hơn ghi?

Để trả kết quả, Cassandra có thể phải đọc memtable và nhiều SSTable, hợp nhất các phiên bản và bỏ qua dữ liệu đã bị xóa. Compaction chậm khiến nhiều file phải được xét hơn; nhiều tombstone khiến việc tìm ít tin còn sống vẫn tốn công.

Channel đông người thường có dữ liệu mới nằm trong disk cache, nhưng lượng truy vấn đồng thời có thể quá lớn. Channel ít hoạt động ít tạo tải ghi, nhưng việc lấy đủ 50 tin có thể phải đọc nhiều bucket.

## Consistency và replication

Bài 2023 nói Discord thực hiện cả đọc và ghi với **quorum consistency**. Quorum yêu cầu đủ số replica tham gia để đạt mức nhất quán được cấu hình; với replication factor 3, quorum thông thường là 2 replica.

Quorum không có nghĩa là mọi thao tác sửa/xóa tự trở thành một transaction nguyên tử. Race condition giữa các cập nhật theo cột vẫn cần được xử lý ở ứng dụng, như sự cố trong [tài liệu 04](04-su-co-va-gioi-han.md).

Nguồn: [2017, Data Modeling / Eventual Consistency; 2023, Our Cassandra Troubles / Data Services Serving Data](NGUON.md). Các câu CQL đọc và phần giải thích con trỏ là ví dụ bổ sung từ schema.
