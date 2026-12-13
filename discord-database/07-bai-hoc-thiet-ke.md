# 07 — Bài học áp dụng cho hệ thống chat

Phần này rút ra nguyên tắc từ hai bài. Những gợi ý áp dụng là diễn giải cho người đọc, không phải mô tả thêm về nội bộ Discord.

## Thiết kế khóa từ truy vấn phổ biến

Nếu thao tác chính là “lấy các tin gần nhất trong một channel”, dữ liệu nên được tổ chức để database biết ngay phạm vi cần đọc. Discord dùng partition key `(channel_id, bucket)` và clustering key `message_id` để thực hiện điều đó.

Thiết kế này phù hợp lịch sử chat theo channel. Nó không tự giải quyết các truy vấn như “tìm mọi tin của một tác giả trên toàn hệ thống” hoặc tìm kiếm toàn văn. Những nhu cầu đó cần thiết kế đường truy cập riêng; hai bài chưa cung cấp cấu trúc cụ thể.

## Giới hạn kích thước partition bằng dữ liệu đo được

Một channel có thể tồn tại nhiều năm nên không thể giả định lịch sử của nó luôn nhỏ. Bucket thời gian tạo nhiều partition thay vì để một partition lớn mãi.

Độ dài bucket cần dựa trên kích thước tin, mức hoạt động của channel lớn và chi phí đọc. Bucket quá dài làm partition lớn; bucket quá ngắn khiến channel ít hoạt động phải đọc nhiều partition để lấy đủ tin.

Không nên sao chép máy móc mốc 10 ngày hoặc 100 MB của Discord năm 2017. Hãy đo phân bố kích thước partition và số bucket phải truy cập cho những truy vấn thực tế của hệ thống cần xây.

## Phân biệt dung lượng lớn và tải tập trung

| Bài toán | Câu hỏi cần đặt | Cơ chế được hai bài minh họa |
|---|---|---|
| Lịch sử quá lớn | Partition tăng đến mức nào sau nhiều năm? | Chia bucket |
| Nhiều người cùng đọc | Bao nhiêu yêu cầu đồng thời vào cùng dữ liệu? | Request coalescing và routing theo channel |
| Đọc nhiều dữ liệu cũ | Mỗi trang phải đọc bao nhiêu bucket/SSTable? | Range scan theo khóa, compaction, tránh bucket rỗng |
| Xóa hàng loạt | Còn bao nhiêu tombstone phải quét? | Theo dõi xóa, repair và thời gian giữ tombstone |

Một cụm còn dư tài nguyên tổng thể vẫn có thể bị chậm vì một nhóm replica đang phục vụ partition nóng. Vì vậy chỉ theo dõi tổng QPS hoặc CPU trung bình là chưa đủ.

## Đưa hành vi xóa và cập nhật vào thiết kế từ đầu

Trong hệ lưu trữ phân tán, xóa có thể tạo thêm công việc trước khi dữ liệu thực sự được dọn. Cần xem xét cả xóa hàng loạt lẫn xung đột sửa/xóa, không chỉ benchmark insert và select.

Trường tùy chọn chưa được đặt giá trị và trường cần xóa giá trị cũ là hai trường hợp khác nhau. Việc bỏ qua các trường không cần ghi giúp tránh tombstone thừa; thao tác xóa thực sự vẫn phải được biểu đạt đúng.

## Đánh giá cả chi phí vận hành

Cassandra đáp ứng tốt giai đoạn đầu nhưng về sau yêu cầu nhiều công sức xử lý GC, compaction và sự cố độ trễ. Một database chỉ nhanh trong benchmark chưa đủ: còn phải xem repair, phục hồi node và hoạt động bảo trì ảnh hưởng thế nào đến người dùng.

Việc Discord chuyển sang ScyllaDB cho thấy lựa chọn phù hợp có thể thay đổi theo quy mô. Nó không chứng minh rằng mọi ứng dụng chat nên bắt đầu với cùng công nghệ.

## Chuẩn bị kiểm chứng trước khi chuyển database

Kinh nghiệm công bố gồm dual-write, chuyển lịch sử theo từng phần có checkpoint, đọc đối chiếu và chuyển database chính sau khi kiểm chứng. Với hệ thống khác, cần bổ sung thiết kế xử lý lỗi từng phía và rollback vì hai bài không mô tả đầy đủ các phần đó.

## Các phép đo nên có khi thử thiết kế tương tự

Đây là đề xuất thực hành rút ra từ các sự cố, không phải danh sách dashboard Discord công bố:

- p95/p99 đọc lịch sử và ghi tin, thay vì chỉ nhìn trung bình.
- Kích thước partition lớn nhất và phân bố tải giữa các partition.
- Số yêu cầu đồng thời, số yêu cầu có thể gộp và lượng truy vấn thực sự xuống database.
- Số bucket cần đọc để trả một trang lịch sử.
- Lượng tombstone bị quét, backlog compaction và thời gian repair.
- Độ trễ trong các tình huống channel ít hoạt động, thông báo lớn và xóa hàng loạt.

Nguồn nền tảng: [hai bài Discord năm 2017 và 2023](NGUON.md).
