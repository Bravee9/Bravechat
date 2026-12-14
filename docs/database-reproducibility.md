# Tái lập dữ liệu và khôi phục snapshot

## SQLite sinh từ mã nguồn

Generator phiên bản 1 dùng seed mặc định `20261213`, ID và khoảng thời gian cố định. Với cùng mã nguồn, cấu hình và phiên bản Python, nó được thiết kế để tái tạo cùng account, server, channel và tin nhắn. Bản tham chiếu được tạo bằng Python **3.14.7**, SQLite **3.50.4**.

Đã đối chiếu hai lần sinh độc lập trên bộ 100 server, 200 account, 10.000 tin: tất cả hàng của cả 5 bảng và schema/index giống nhau, dù batch size lần lượt là 311 và 997. Test hồi quy nằm trong `discord-local/test_database.py`. Không sinh lại thêm một bộ 100 triệu tin để đối chiếu toàn bộ trong bước kiểm tra này.

Điều này không đồng nghĩa file database giống từng byte: commit counter, bố trí trang, WAL và metadata nội bộ có thể khác. So sánh SHA-256 của hai file `.sqlite3` không phải cách xác nhận dữ liệu logic giống nhau.

Không đổi seed, số lượng, nội dung template hoặc phiên bản runtime nếu cần tái lập bộ tham chiếu. Những cập nhật AI, import thêm, sửa/xóa sau khi sinh không được tái tạo chỉ bằng seed; cần backup chúng.

## PostgreSQL của Bravechat

Nhập lại từ cùng SQLite giữ được ID/nội dung/thời gian tin nguồn và quan hệ dữ liệu theo quy tắc importer. Tuy nhiên, toàn bộ PostgreSQL không giống hệt lần trước vì có timestamp mặc định `now()`, password hash/credential ngẫu nhiên và dữ liệu phát sinh từ ứng dụng. Không biến credential thành giá trị cố định chỉ để làm dữ liệu tái lập.

Để giữ một trạng thái PostgreSQL cụ thể, dùng snapshot thay vì sinh lại. Trên máy phát triển hiện tại đã tạo:

- `.local/backups/bravechat_lab.snapshot.dump`: archive PostgreSQL custom format, gồm schema và dữ liệu.
- `.local/backups/snapshot-manifest.json`: dung lượng, SHA-256 và phiên bản PostgreSQL.
- `.local/backups/restore-verification.json`: kết quả khôi phục thử.

Snapshot này chứa bản PostgreSQL mẫu **61.422 tin**, **38.514 user**, **15 server/channel** và các bảng liên quan; không chứa toàn bộ 100 triệu tin SQLite. Đã restore vào database UUID tạm riêng, kiểm tra số lượng và constraint rồi chỉ xóa database thử. Database đang chạy không bị thay thế.

Archive có dữ liệu riêng của môi trường local, bao gồm password hash và dữ liệu phiên; **không đưa lên GitHub**. Toàn bộ `.local/` đã được ignore. Credential kết nối, JWT secret trong `.env.lab` và PostgreSQL cluster roles là thành phần riêng, không nằm trong snapshot này.

Khôi phục bằng `pg_restore` vào một database mới/rỗng, với tham số kết nối lấy từ môi trường; không ghi đè database đang hoạt động khi chưa có mục đích rõ ràng. Snapshot bảo toàn dữ liệu tại thời điểm chụp, không tự bao gồm thay đổi về sau.

## Xem cấu trúc dạng bảng và ERD

- Prisma Studio local: `http://127.0.0.1:5555` — xem dữ liệu theo bảng và các quan hệ.
- [ERD](database-erd.md) — bảng/cột/PK/FK được trích từ PostgreSQL thực tế.
- [Schema SQL](database-schema.sql) — chỉ có cấu trúc, không có dữ liệu hay credential.

Database hiện được host trên máy local, không phải một database cloud được tạo bởi GitHub. Có thể vẽ ERD chỉ từ schema, không cần nhập đủ 100 triệu tin.
