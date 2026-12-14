# Database tin nhắn chạy local

Đây là bộ SQLite **phiên bản 1**, giữ lại để tái lập bộ tin nhắn ban đầu. Để sinh toàn bộ schema Bravechat (21 bảng, gồm reaction, reply, attachment, DM...), dùng [bộ sinh PostgreSQL phiên bản 2](../docs/complete-database-generator.md).

Database thực tế dùng **SQLite**, chạy với Python standard library trên Windows, không cần cài package hay bật Docker. Schema tổ chức tin theo `channel_id`, bucket 10 ngày và `message_id` chứa thời gian. Đây là bản local phục vụ sinh dữ liệu và kiểm tra truy vấn; không có replication, tombstone hay khả năng chịu tải của ScyllaDB. [Schema CQL](schema-scylla.cql) là thiết kế đích riêng, chưa được triển khai hay đồng bộ tự động.

## Bộ dữ liệu tham chiếu

Bộ dữ liệu đã tạo và kiểm chứng trong quá trình phát triển gồm **100.000.000 tin nhắn, 1.000.000 account, 1.000.000 server và 1.000.000 channel**, khoảng **10,038 GiB** gồm cả index tác giả. File database dung lượng lớn không được đưa lên GitHub. Sau khi clone, chạy generator bên dưới hoặc cung cấp file đã sinh tại `data/discord.sqlite3`.

[Báo cáo kiểm chứng](verification-report.json) xác nhận số tin của toàn bộ 1 triệu channel và phân bố thực tế theo nhóm server/account. Bộ kiểm thử chức năng cũng đã qua. Chưa đo khả năng chịu tải 1 triệu request/giây.

## Quy mô mặc định

- 1.000.000 account.
- 1.000.000 server, mỗi server có một channel `general`: tổng 1.000.000 channel.
- 100.000.000 tin nhắn trên khoảng thời gian năm 2025 UTC.
- Nội dung hiện dùng 12 câu mẫu ngắn; **chưa phải nội dung do model AI sinh**. Nhập JSONL để dùng nội dung AI sau này.
- Không tạo bảng membership/phân quyền, file đính kèm hay full-text search trong phiên bản này.

Phân bố server ở quy mô mặc định:

| Nhóm | Số server | Tổng tin nhắn |
|---|---:|---:|
| Mega | 10 | 10.000.000 |
| Large | 990 | 30.000.000 |
| Medium | 99.000 | 45.000.000 |
| Small | 800.000 | 15.000.000 |
| Inactive | 100.000 | 0 |

Server được phân nhóm bằng phép hoán vị để tránh dồn toàn bộ server lớn vào một dải ID. Trong mỗi nhóm, số tin chia gần đều; giữa các nhóm chênh lệch lớn. Đây là phân bố theo tầng có thể tái lập, không phải Zipf chính xác.

Account được xáo trộn theo seed: 1% account nhận khoảng 50% tin, 9% tiếp theo khoảng 30%, 90% còn lại khoảng 20%. Tác giả được chọn ngẫu nhiên có trọng số; số tin từng account không bị ép đúng một quota. Hiện chưa mô phỏng nhóm thành viên riêng cho từng server: một account có thể xuất hiện ở nhiều server.

## Sinh và tiếp tục sau khi dừng

Mở PowerShell trong thư mục này:

```powershell
python generate.py
```

Database nằm tại `data/discord.sqlite3`. Chạy lại đúng lệnh/config sẽ tiếp tục từ checkpoint, không nạp trùng. Mỗi batch và checkpoint được commit cùng transaction. Seed mặc định `20261213` cho phép tái tạo dữ liệu.

Generator giữ RAM ở mức batch, cache SQLite khoảng 128 MiB và mảng account khoảng 4 MB; không giữ 100 triệu tin trong RAM. Giữ tối thiểu 4 GiB trống trên ổ chứa database, dừng có checkpoint nếu chạm ngưỡng. Dung lượng thực phụ thuộc nội dung và index; câu mẫu ngắn không đại diện cho tin AI dài hoặc file đính kèm.

Nếu không đủ đĩa cho author index, phần tin nhắn vẫn được giữ. Có thể bỏ qua index tác giả và hoàn tất bằng:

```powershell
python generate.py --skip-author-index
```

Khi đủ đĩa, chạy lại `python generate.py` để tạo index tác giả. Xây index cần cả không gian tạm và WAL ngoài kích thước index cuối.

Sinh bộ nhỏ riêng để thử nhanh:

```powershell
python generate.py --db data/demo.sqlite3 --servers 1000 --accounts 1000 --messages 100000
```

Không đổi số lượng/seed trên một file đã có config; dùng đường dẫn database khác.

## Xem và truy vấn

```powershell
python manage.py status
python manage.py status --exact
python manage.py verify
python manage.py recent 1323802873036800001 --limit 10
python manage.py author 1323802873036800001 --limit 10
```

ID mẫu ở trên là server/channel/account đầu tiên. Các loại entity nằm ở các bảng khác nhau nên có thể dùng cùng giá trị ID; đây không phải mô phỏng namespace ID toàn cục của Discord.

`recent` trả các tin mới nhất, dùng `--before MESSAGE_ID` để lấy trang trước. SQLite có thể duyệt primary key ngược qua nhiều bucket; ScyllaDB cần ứng dụng truy vấn từng partition. `author` cần index tác giả và sắp xếp tập kết quả của tác giả theo ID.

`status` lấy tiến độ từ metadata, không quét toàn bộ tin. `status --exact` đếm tin thực tế. `verify` quét nhóm tin theo channel để đối chiếu quota của **toàn bộ 1 triệu channel**, tính tổng và phân bố tin thực tế, sau đó kiểm tra thứ tự/bucket ở 35 channel mẫu cùng query plan. Nó không chạy integrity scan toàn bộ file 100 triệu hàng.

Khi có index tác giả, `verify` còn tính số tin thực tế theo ba nhóm account và min/max tin mỗi account. Với bộ đầy đủ, bước xác minh cần đọc nhiều GB dữ liệu nên có thể mất vài phút.

## Nhập dữ liệu AI

Một dòng JSONL là một tin; `channel_id` và `author_id` phải tồn tại. Để tránh mất chính xác số nguyên khi dùng JavaScript, có thể biểu diễn ID bằng chuỗi số trong JSON:

```json
{"channel_id":"1323802873036800001","message_id":"1451282192793600001","author_id":"1323802873036800001","content":"Nội dung do AI sinh"}
```

`message_id` cần là ID mới, thuộc signed int64 và có phần thời gian theo Snowflake (`timestamp_ms = (id >> 22) + 1420070400000`). Generator hiện cấp ID offline, không phải dịch vụ sinh Snowflake phân tán thời gian thực. Bên sinh AI phải cấp ID không trùng trong cùng channel; schema local không ép unique ID xuyên mọi channel.

```powershell
python manage.py import-jsonl messages-ai.jsonl
python manage.py import-jsonl messages-ai.jsonl --update-content
python manage.py edit CHANNEL_ID MESSAGE_ID "Nội dung mới"
python manage.py delete CHANNEL_ID MESSAGE_ID
```

Mặc định import thêm tin mới. Dùng `--update-content` để **thay câu mẫu bằng nội dung AI** trên tin đã có, giữ nguyên ID/tác giả/số lượng; lúc đó JSONL chỉ cần `channel_id`, `message_id`, `content`. Nếu không tìm thấy tin thì báo lỗi, không tự tạo lại tin đã xóa.

Mỗi file import là một transaction: lỗi một dòng sẽ rollback toàn file; nên chia file vừa phải để hạn chế WAL. Lệnh import không tự tạo account/server/channel. Sau khi thêm/xóa tin, `verify` theo quota generator ban đầu có thể báo sai số lượng một cách đúng đắn; `status --exact` vẫn dùng được. Nếu chỉ cập nhật nội dung, quota ban đầu vẫn giữ nguyên.

## Kiểm thử và giới hạn

```powershell
python -m unittest -v
```

Kiểm thử bao gồm số lượng, khóa ngoại, ID không trùng trên bộ mẫu, phân trang xuyên bucket, sửa/xóa, không hồi sinh ngầm tin đã xóa, kiểm tra toàn vẹn bộ mẫu và tiếp tục sinh sau ngắt.

Các câu SQL mẫu để dùng trong trình quản lý SQLite nằm ở [queries.sql](queries.sql).

Chưa benchmark tải và **chưa xác nhận 1 triệu request/giây**. Chưa có HTTP/gRPC server; có CLI và các hàm Python trong `db.py` để thao tác trực tiếp. SQLite có một writer tại một thời điểm, nên kết quả của nó không dùng để suy ra hiệu năng cụm ScyllaDB.

[Tài liệu kiến trúc Discord](../discord-database/README.md)
