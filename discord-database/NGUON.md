# Nguồn và quy ước

Bộ tài liệu được biên soạn từ hai bài viết bên dưới. Các liên kết bài gốc đã được kiểm tra khi đóng gói repository; nội dung không xác nhận trạng thái kiến trúc Discord sau các mốc trong bài.

## Nguồn A — Bài năm 2017

**How Discord Stores Billions of Messages** — Stanislav Vishnevskiy, ngày 13/01/2017.

[Mở bài viết gốc trên Discord](https://discord.com/blog/how-discord-stores-billions-of-messages)

Các phần được dùng: What we were doing; Choosing the Right Database; Data Modeling; Dark Launch; Eventual Consistency; Performance; The Big Surprise; The Future; Conclusion.

Đóng góp chính: MongoDB ban đầu, Cassandra schema, Snowflake, bucket 10 ngày, tombstone, race condition sửa/xóa và các mốc tải năm 2017.

## Nguồn B — Bài năm 2023

**How Discord Stores Trillions of Messages** — Bo Ingram, ngày 06/03/2023.

[Mở bài viết gốc trên Discord](https://discord.com/blog/how-discord-stores-trillions-of-messages)

Các phần được dùng: Our Cassandra Troubles; Changing Our Architecture; Data Services Serving Data; A Very Big Migration; Several Months Later…

Đóng góp chính: cụm Cassandra 177 node, hot partition, data services viết bằng Rust, consistent hash routing, migration sang ScyllaDB và các số liệu p99 sau chuyển đổi.

## Cách đọc tài liệu

- Các sự kiện và số liệu luôn gắn với thời kỳ bài nguồn mô tả.
- Schema `messages` là bản rút gọn có trong bài, không phải toàn bộ mô hình dữ liệu Discord.
- Sơ đồ là bản tóm tắt do bộ tài liệu này dựng lại.
- Ví dụ CQL đọc, pseudocode và các khuyến nghị áp dụng được ghi rõ là phần diễn giải.
- Đoạn tính bucket đã được làm rõ đơn vị mili giây và sửa lỗi tên biến trong bản nguồn.
- Hình ảnh/đồ thị không nằm trong các bản văn được cung cấp nên không được dùng để suy ra số liệu bổ sung.

## Thuật ngữ

| Thuật ngữ | Cách hiểu trong bộ tài liệu |
|---|---|
| Node | Một nút database trong cụm |
| Partition | Nhóm hàng có chung partition key |
| Replica | Bản sao dữ liệu trên một node |
| Clustering key | Khóa định danh và sắp thứ tự các hàng trong partition |
| Bucket | Chỉ số một cửa sổ thời gian cố định |
| Snowflake | ID có thành phần thời gian, có thể sắp theo thời gian |
| Tombstone | Dấu ghi nhận việc xóa dữ liệu |
| Compaction | Quá trình hợp nhất các file dữ liệu và xử lý phiên bản/dữ liệu xóa theo điều kiện |
| Repair | Quá trình chống sai lệch, đồng bộ dữ liệu giữa replica |
| Request coalescing | Gộp các yêu cầu trùng nhau để dùng chung một công việc đang chạy |
| Backfill | Chuyển hoặc bổ sung dữ liệu lịch sử vào hệ thống đích |
| Cutover | Chuyển đường phục vụ chính sang hệ thống mới |
| p99 | Phân vị 99 của độ trễ trong tập đo |

[Quay lại mục lục](README.md)
