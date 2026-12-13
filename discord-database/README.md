# Discord lưu trữ và phục vụ hàng trăm triệu tin nhắn như thế nào?

Bộ tài liệu tiếng Việt này chia nhỏ và giải thích hai bài viết kỹ thuật do bạn cung cấp. Trọng tâm là cấu trúc database, cách truy vấn tin nhắn và những vấn đề xuất hiện khi hệ thống lớn dần.

**Phạm vi thời gian:** đây là kiến trúc được mô tả trong các bài công bố năm 2017 và 2023, không phải xác nhận kiến trúc Discord hiện tại.

Cần phân biệt hai đại lượng:

- **Tốc độ phát sinh:** bài năm 2017 nêu hơn **120 triệu tin nhắn mỗi ngày**.
- **Tổng dữ liệu lưu trữ:** đầu năm 2022, cụm Cassandra đã lưu **hàng nghìn tỷ tin nhắn**; thông tin này được công bố trong bài năm 2023.

## Thứ tự đọc

| Tài liệu | Nội dung chính |
|---|---|
| [01 — Bối cảnh và tiến hóa kiến trúc](01-boi-canh-va-tien-hoa.md) | MongoDB → Cassandra → ScyllaDB; bài toán đọc/ghi thực tế |
| [02 — Cấu trúc bảng và phân vùng](02-cau-truc-bang-va-phan-vung.md) | Partition key, clustering key, Snowflake, bucket thời gian |
| [03 — Luồng ghi và đọc tin nhắn](03-luong-ghi-va-doc.md) | Commit log, memtable, SSTable, phân trang và đọc xuyên bucket |
| [04 — Những sự cố khi mở rộng](04-su-co-va-gioi-han.md) | Hot partition, tombstone, GC, compaction, tranh chấp sửa/xóa |
| [05 — Data services bảo vệ database](05-data-services.md) | Rust, gRPC, gộp yêu cầu và định tuyến theo channel |
| [06 — Chuyển sang ScyllaDB](06-migration-sang-scylladb.md) | Dual-write, backfill, kiểm chứng và số liệu sau chuyển đổi |
| [07 — Bài học áp dụng cho hệ thống chat](07-bai-hoc-thiet-ke.md) | Nguyên tắc thiết kế và giới hạn khi áp dụng |
| [Nguồn và quy ước](NGUON.md) | Hai bản văn gốc, phạm vi diễn giải và lưu ý về số liệu |

Nếu chỉ muốn hiểu **cấu trúc database**, đọc 02 → 03 → 04. Nếu muốn hiểu **cách chịu tải lớn**, đọc thêm 05 → 06.

## Sơ đồ tổng quan

Sơ đồ sau tóm tắt kiến trúc sau khi chuyển đổi được bài năm 2023 mô tả:

```mermaid
flowchart TD
    U[Người dùng] --> A[API monolith]
    A --> R[Định tuyến consistent hash theo channel_id]
    R --> D[Data services viết bằng Rust]
    D --> C[Gộp các yêu cầu đọc trùng nhau đang diễn ra]
    C --> S[Cụm ScyllaDB]
    S --> P[Partition: channel_id và bucket]
    P --> M[Tin nhắn xếp theo message_id giảm dần]
```

Cốt lõi của thiết kế: lưu các tin nhắn thường được đọc cùng nhau trong cùng partition; dùng bucket để hạn chế partition tăng mãi; dùng dịch vụ trung gian để giảm lượng truy vấn trùng nhau khi nhiều người cùng mở một kênh.

Nguồn xuyên suốt: [bài 2017 và bài 2023](NGUON.md).

Bản triển khai thử nghiệm đã được bổ sung tại [discord-local](../discord-local/README.md): database SQLite local, bộ sinh dữ liệu và schema CQL đích cho ScyllaDB. Bản local chưa xác nhận mức tải 1 triệu request/giây.
