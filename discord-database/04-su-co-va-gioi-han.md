# 04 — Những sự cố khi mở rộng

Hai bài cho thấy cả số bản ghi, phân bố tải lẫn lịch sử xóa dữ liệu đều ảnh hưởng đến độ trễ. Một channel chỉ còn một tin nhắn vẫn có thể gây truy vấn rất chậm.

## 1. Hot partition: quá nhiều yêu cầu vào cùng một chỗ

Partition `(channel_id, bucket)` tập hợp dữ liệu được đọc cùng nhau. Nhưng một thông báo lớn có thể khiến rất nhiều người cùng đọc partition đó.

Trong cụm Cassandra được bài 2023 mô tả, lượng đọc đồng thời không được kiểm soát có thể làm replica node tụt lại. Những truy vấn khác dùng chung các node ấy cũng chậm theo. Do Discord dùng quorum cho đọc và ghi, tác động lan rộng hơn channel ban đầu.

Thêm node giúp tăng năng lực tổng thể, nhưng không tự chia nhỏ một partition đang nóng. Cần giảm tải trùng lặp và kiểm soát truy cập từ phía dịch vụ; xem [tài liệu 05](05-data-services.md).

## 2. Tombstone: xóa không có nghĩa là biến mất ngay

Trong Cassandra, xóa được ghi lại bằng tombstone để thông tin xóa có thể được truyền tới replica, kể cả replica tạm thời không khả dụng. Khi đọc, hệ thống phải nhận biết và bỏ qua dữ liệu bị đánh dấu xóa.

Bài 2017 kể một channel bị xóa hàng triệu tin, chỉ còn một tin. Việc mở channel vẫn phải quét lượng tombstone rất lớn, dẫn đến thời gian tải khoảng 20 giây và các đợt stop-the-world GC khoảng 10 giây lặp lại.

Discord xử lý bằng hai thay đổi:

- Giảm thời gian giữ tombstone từ mặc định 10 ngày xuống 2 ngày, trong bối cảnh họ chạy repair mỗi đêm.
- Ghi nhận bucket rỗng để tránh tiếp tục quét lại bucket đó ở những lần đọc sau.

Mốc 2 ngày là cấu hình gắn với lịch repair của họ, không phải công thức chung. Hết thời gian giữ cũng không có nghĩa tombstone biến mất tức thì: việc loại bỏ còn gắn với compaction và các điều kiện an toàn. Nếu replica bỏ lỡ thông tin xóa, việc dọn tombstone quá sớm có thể làm dữ liệu cũ xuất hiện lại.

## 3. Ghi null cũng tạo tombstone

Bài 2017 nêu schema đầy đủ có 16 cột, trong khi tin nhắn trung bình chỉ đặt giá trị cho khoảng 4 cột. Ghi `null` cho 12 cột còn lại tạo ra 12 tombstone không cần thiết.

Discord đổi sang chỉ ghi các giá trị khác null. Cần phân biệt:

- Tạo tin nhắn với một trường tùy chọn chưa có giá trị: có thể bỏ qua trường ấy.
- Xóa giá trị đã tồn tại của một trường: vẫn cần biểu đạt thao tác xóa.

Khuyến nghị “chỉ ghi giá trị khác null” không có nghĩa ứng dụng có thể bỏ mọi thao tác xóa trường cũ.

## 4. Race condition giữa sửa và xóa

Cassandra cập nhật theo kiểu upsert và giải quyết xung đột theo timestamp ở cấp cột. Nếu một thao tác xóa và một thao tác sửa phần nội dung cạnh tranh, Discord đã gặp hàng chỉ còn primary key và nội dung, trong khi `author_id` bị thiếu.

Ghi lại toàn bộ tin khi sửa có nguy cơ khôi phục tin đã xóa. Cách Discord chọn trong bài 2017 là kiểm tra một trường bắt buộc, ở đây là `author_id`, rồi xóa hàng nếu trường đó null.

Hai bài không công bố đầy đủ timestamp hoặc thứ tự cập nhật của mọi tình huống. Không nên suy ra rằng cứ sửa và xóa đồng thời là chắc chắn tạo ra lỗi này.

## 5. Compaction và GC làm tăng công vận hành

Khi compaction không theo kịp, đọc phải xử lý nhiều SSTable hơn. Bản thân compaction lại tiêu thụ tài nguyên, có thể tiếp tục làm tăng độ trễ. JVM GC cũng gây các khoảng dừng khó dự đoán.

Discord từng phải làm “gossip dance”: rút node khỏi luồng phục vụ để compact, cho node trở lại nhận các ghi bị lỡ qua hinted handoff, rồi lặp lại đến khi giải quyết backlog. Đây là biện pháp chữa cháy được kể trong bài, không phải quy trình vận hành được đề xuất cho mọi cụm.

| Vấn đề | Thay đổi được Discord mô tả |
|---|---|
| Partition quá lớn | Chia theo bucket thời gian |
| Đọc trùng nhau dồn dập | Data services và request coalescing |
| Quét quá nhiều tombstone | Điều chỉnh thời gian giữ theo lịch repair, tránh bucket rỗng |
| Null tạo tombstone thừa | Chỉ ghi các giá trị cần thiết |
| Hàng thiếu trường bắt buộc sau sửa/xóa | Nhận diện và xóa hàng không hợp lệ |
| GC và compaction gây nhiều sự cố | Tối ưu vận hành rồi chuyển sang ScyllaDB |

Nguồn: [2017, Eventual Consistency / The Big Surprise; 2023, Our Cassandra Troubles](NGUON.md).
