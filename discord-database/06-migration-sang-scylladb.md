# 06 — Chuyển hàng nghìn tỷ tin nhắn sang ScyllaDB

Discord cần chuyển dữ liệu không gián đoạn dịch vụ và hoàn thành đủ nhanh để thoát khỏi tình trạng thường xuyên chữa cháy trên Cassandra. Họ kết hợp ghi mới vào hai hệ thống, chuyển lịch sử và so sánh kết quả đọc trước khi đổi database chính.

## Vì sao ScyllaDB?

Bài 2023 nêu các yếu tố hấp dẫn: tương thích Cassandra, triển khai bằng C++, không có Java GC, kiến trúc shard-per-core để cô lập workload tốt hơn và kỳ vọng cải thiện repair.

Discord đã có kinh nghiệm vận hành các database khác trên ScyllaDB trước khi chuyển cụm tin nhắn lớn nhất. Trong thử nghiệm, truy vấn ngược chiều sắp xếp của bảng chưa đủ nhanh. Với bảng xếp `message_id DESC`, quét tăng dần là một ví dụ reverse query. Nhóm ScyllaDB cải thiện khả năng này, gỡ một trở ngại trước migration.

## Hạ tầng đích

Discord dựng cụm ScyllaDB với mô hình lưu trữ họ gọi là “super-disk”: dùng Local SSD cho tốc độ, đồng thời dùng RAID để mirror dữ liệu sang persistent disk nhằm tăng độ bền.

Hai bài không nêu đầy đủ RAID level hay toàn bộ hành vi khi lỗi xảy ra, nên mô tả trên không đủ để tái tạo cấu hình triển khai.

## Các bước chuyển đổi

1. **Dựng cụm đích.** Chuẩn bị ScyllaDB và tối ưu cho workload.
2. **Dual-write dữ liệu mới.** Bắt đầu ghi mới vào cả Cassandra và ScyllaDB trong khi chuyển dữ liệu lịch sử.
3. **Backfill dữ liệu cũ.** Thử Spark migrator; sau tuning, thời gian hoàn thành dự kiến khoảng ba tháng.
4. **Đổi công cụ backfill.** Mở rộng thư viện Rust đã có để đọc theo token range, checkpoint cục bộ bằng SQLite và ghi sang ScyllaDB. Ước tính mới là chín ngày.
5. **Xử lý phần dữ liệu bị kẹt.** Một vài token range chứa quá nhiều tombstone làm đọc timeout khi tiến độ đạt 99,9999%; compact các range đó để hoàn thành.
6. **Kiểm chứng.** Gửi một tỷ lệ nhỏ các lần đọc tới cả hai database và so sánh kết quả tự động; bài cũng ghi nhận cụm đích chịu được đầy đủ production traffic.
7. **Cutover.** Chuyển ScyllaDB thành database chính vào tháng 5/2022.

Token range là cách chia công việc theo không gian phân phối dữ liệu của cụm; không phải khoảng ngày như bucket ở schema ứng dụng. Checkpoint cho phép ghi nhận tiến độ của từng phần chuyển dữ liệu.

## Điều gì làm kế hoạch đơn giản hơn?

Ban đầu, Discord dự định dùng mốc thời gian để đưa dữ liệu mới sang ScyllaDB trước, rồi chuyển lịch sử sau. Khi công cụ Rust cho tốc độ tốt hơn, họ có thể chuyển xong lịch sử rồi đổi toàn bộ database chính một lần, bỏ phương án chia đường đọc theo mốc thời gian.

Tốc độ migration đạt đỉnh **3,2 triệu tin nhắn/giây**. Đây là tốc độ chuyển dữ liệu lịch sử, không phải lượng tin nhắn mới mà người dùng gửi mỗi giây. Chín ngày là ước tính công cụ đưa ra; bài không công bố một thời lượng hoàn thành chính xác để đồng nhất với ước tính đó.

## Kết quả được công bố năm 2023

| Chỉ số | Cassandra | ScyllaDB |
|---|---|---|
| Số node | 177 | 72 |
| Dung lượng đĩa mỗi node | Trung bình 4 TB | 9 TB |
| p99 lấy tin nhắn lịch sử | Khoảng 40–125 ms | Khoảng 15 ms |
| p99 chèn tin nhắn | Khoảng 5–70 ms | Ổn định khoảng 5 ms |

p99 là phân vị 99 của độ trễ, không phải độ trễ trung bình. Các số liệu này là kết quả Discord báo cáo trong môi trường của họ, sau cả thay đổi database và kiến trúc truy cập dữ liệu.

Không thể lấy tỷ lệ giảm node để kết luận mức tiết kiệm chi phí tương ứng: dung lượng và cấu hình mỗi node đã thay đổi, còn hai bài không cung cấp tổng chi phí vận hành. Cũng không nên dùng số liệu thử nghiệm Cassandra năm 2017 để đối chiếu trực tiếp với p99 năm 2023, vì workload, quy mô và cách báo cáo khác nhau.

## Những chi tiết migration chưa được công bố

Hai bài không mô tả đầy đủ cơ chế retry khi dual-write chỉ thành công một phía, thứ tự xử lý update/delete cạnh tranh với backfill, hay kế hoạch rollback sau cutover. Các bước trên là tóm tắt kinh nghiệm được công bố, chưa phải runbook migration có thể chạy nguyên trạng.

Nguồn: [2023, Changing Our Architecture / A Very Big Migration / Several Months Later…](NGUON.md).
