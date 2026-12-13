# 01 — Bối cảnh và tiến hóa kiến trúc

Discord phải lưu lịch sử chat lâu dài và cho phép người dùng truy cập lại từ nhiều thiết bị. Dữ liệu vừa tăng theo thời gian, vừa cần đáp ứng các lần đọc ngẫu nhiên như mở kênh ít hoạt động hoặc nhảy đến một tin nhắn cũ.

## Các mốc được hai bài viết ghi nhận

| Thời điểm | Hệ thống và quy mô |
|---|---|
| Đầu 2015 | Phiên bản ban đầu dùng một MongoDB replica set |
| Khoảng tháng 11/2015 | Khoảng 100 triệu tin nhắn đã lưu; dữ liệu và index không còn vừa RAM, độ trễ trở nên khó đoán |
| Bài công bố tháng 1/2017 | Đã chuyển sang Cassandra; hơn 120 triệu tin nhắn/ngày; cụm 12 node, replication factor 3 |
| Đến năm 2020 | Đã chuyển các database khác sang ScyllaDB; cụm lưu tin nhắn vẫn dùng Cassandra |
| Đầu 2022 | Cụm tin nhắn Cassandra có 177 node, lưu hàng nghìn tỷ tin nhắn |
| Tháng 5/2022 | Chuyển database tin nhắn chính sang ScyllaDB |
| Bài công bố tháng 3/2023 | Báo cáo cụm ScyllaDB 72 node và độ trễ ổn định hơn |

Mốc công bố bài viết và mốc diễn ra thay đổi không giống nhau: cuộc chuyển đổi được bài năm 2023 kể lại đã diễn ra vào tháng 5/2022.

## Vì sao MongoDB ban đầu phù hợp?

Discord xây bản đầu trong chưa đầy hai tháng. MongoDB giúp phát triển nhanh, và một replica set đơn giản đủ cho giai đoạn đầu. Tin nhắn nằm trong một collection với compound index trên `channel_id` và `created_at`.

Theo bài 2017, khi đạt khoảng 100 triệu tin nhắn lưu trữ, dữ liệu cùng index vượt khả năng chứa của RAM và latency bắt đầu thất thường. Đây là giới hạn của cấu hình và workload Discord khi đó, không chứng minh rằng mọi hệ thống MongoDB đều gặp giới hạn ở 100 triệu bản ghi.

## Tổng số tin nhắn chưa mô tả hết độ khó

Bài 2017 ghi nhận tỷ lệ đọc/ghi khoảng 50/50 và các lần đọc rất ngẫu nhiên:

| Loại cộng đồng | Hành vi | Tác động lên việc đọc |
|---|---|---|
| Chủ yếu voice chat | Vài ngày mới có một vài tin nhắn | Lấy 50 tin gần nhất có thể phải tìm trên khoảng thời gian dài |
| Nhóm chat riêng hoạt động đều | Khoảng 100 nghìn đến 1 triệu tin/năm, ít thành viên | Dữ liệu mới nhưng không được đọc đủ thường xuyên để luôn nằm trong cache |
| Cộng đồng công khai lớn | Nhiều thành viên, nhiều tin nhắn | Dữ liệu gần đây được đọc liên tục, thường có trong disk cache; khi quá đông có thể tạo điểm nóng |

Các tính năng như nhảy đến tin được ghim, xem lượt nhắc tên hay tìm kiếm còn tạo thêm nhu cầu truy cập lịch sử cũ. Hai bài không trình bày kiến trúc hệ thống tìm kiếm toàn văn.

## Vì sao chọn Cassandra, rồi tiếp tục thay đổi?

Discord muốn mở rộng bằng cách thêm node, tự chịu lỗi node, có hiệu năng dự đoán được và giảm công vận hành. Cassandra cho phép tổ chức dữ liệu theo truy vấn của một channel, đồng thời phân phối các partition trên cụm.

Nhưng khi dữ liệu tăng lên hàng nghìn tỷ tin nhắn, cụm gặp hot partition, compaction chậm và JVM garbage collection gây tăng độ trễ. Mục tiêu “ít bảo trì” ban đầu không còn đạt được ở quy mô này.

ScyllaDB được chọn sau thử nghiệm, với tính tương thích Cassandra, kiến trúc shard-per-core và việc không dùng Java GC. Discord đồng thời bổ sung data services ở phía trước database, vì đổi engine không tự loại bỏ hot partition.

Nguồn: [2017, các phần What we were doing / Choosing the Right Database / The Future; 2023, các phần Our Cassandra Troubles / Changing Our Architecture](NGUON.md).
