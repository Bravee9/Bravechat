# 05 — Data services bảo vệ database

Discord không chỉ thay Cassandra bằng ScyllaDB. Họ bổ sung một lớp dịch vụ trung gian giữa API monolith và database để giảm tải đọc trùng lặp, nhất là khi nhiều người cùng mở một channel.

## Vai trò của lớp trung gian

Data services được viết bằng Rust, sử dụng hệ sinh thái Tokio cho I/O bất đồng bộ và có driver kết nối Cassandra/ScyllaDB. Theo bài 2023, các dịch vụ này có xấp xỉ một gRPC endpoint cho mỗi truy vấn database và chủ ý không chứa business logic.

```text
API monolith
    → định tuyến theo channel_id
    → một instance data service
    → database
```

Đây là nơi Discord xử lý việc truy cập dữ liệu đồng thời. Các quy tắc sản phẩm vẫn thuộc tầng ứng dụng theo cách phân tách mà bài viết mô tả.

## Request coalescing: gộp những lần đọc trùng nhau đang diễn ra

Giả sử nhiều người cùng yêu cầu đọc một hàng:

1. Yêu cầu đầu tiên tạo một worker task.
2. Các yêu cầu tương ứng đến khi task còn chạy sẽ đăng ký nhận kết quả của task đó.
3. Worker truy vấn database một lần.
4. Kết quả được trả cho các bên đang chờ.

```mermaid
sequenceDiagram
    participant A as Người dùng A
    participant B as Người dùng B
    participant D as Data service
    participant DB as Database
    A->>D: Đọc hàng X
    D->>DB: Truy vấn X
    B->>D: Đọc hàng X khi truy vấn đang chạy
    Note over D: B đăng ký chờ cùng worker
    DB-->>D: Kết quả X
    D-->>A: Kết quả X
    D-->>B: Kết quả X
```

Trong một ví dụ lý tưởng, 1.000 yêu cầu giống nhau cùng chồng lấn thời gian có thể dùng chung một lần đọc. Đây là ví dụ giải thích, không phải tỷ lệ giảm tải mà bài công bố.

Coalescing không đồng nghĩa với cache giữ kết quả lâu dài. Bài mô tả việc dùng chung một task đang thực thi; không đưa ra TTL cache. Nó cũng không có nghĩa mọi yêu cầu trong cùng channel đều có thể gộp: đọc hai hàng khác nhau vẫn là hai công việc khác nhau.

## Vì sao cần consistent hash routing?

Nếu các yêu cầu cùng channel bị phân tán ngẫu nhiên ra nhiều instance, mỗi instance có thể tự tạo worker đọc cùng một dữ liệu. Hiệu quả gộp bị giảm.

Discord dùng consistent hash với routing key là `channel_id` để các yêu cầu của cùng channel đi đến cùng instance data service. Khi gặp các lần đọc trùng nhau, instance đó có cơ hội dùng chung worker.

Đây là hai cơ chế ở hai tầng:

| Tầng | Khóa được mô tả | Mục đích |
|---|---|---|
| Định tuyến data service | `channel_id` | Đưa yêu cầu cùng channel tới cùng instance |
| Phân vùng database | `(channel_id, bucket)` | Phân phối và tổ chức dữ liệu lưu trữ |

## Tác dụng và giới hạn

Ví dụ điển hình là một thông báo `@everyone`: nhiều người mở ứng dụng gần như cùng lúc và đọc cùng nội dung. Gộp yêu cầu giúp giảm lượng truy vấn trực tiếp tới database trong đợt tăng tải này.

Tuy vậy, nhiều lần đọc khác nhau vẫn có thể làm partition nóng. Bài 2023 cho biết sau khi thêm data services, cụm Cassandra vẫn còn hot partition và latency tăng, chỉ ít thường xuyên hơn.

Bài đặt mục tiêu kiểm soát concurrency, nhưng không công bố thuật toán giới hạn đồng thời cụ thể, kích thước hàng đợi, timeout hay cơ chế backpressure. Không thể suy ra rằng mọi request trong channel đều bị xử lý tuần tự hoặc mỗi channel chỉ có một truy vấn chạy tại một thời điểm.

Nguồn: [2023, Data Services Serving Data](NGUON.md).
