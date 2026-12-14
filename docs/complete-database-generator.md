# Bộ sinh toàn bộ database Bravechat — phiên bản 2

Đây là bộ sinh dữ liệu cho **tất cả 21 model nghiệp vụ** trong schema Prisma hiện tại, trực tiếp vào PostgreSQL lab. Bộ SQLite cũ chỉ lưu tin nhắn cơ bản vẫn được giữ để tái lập dữ liệu phiên bản 1; nó không phải bộ sinh đầy đủ này.

## Chạy trên local

Sau khi cài dependency và chuẩn bị PostgreSQL theo [hướng dẫn lab](synthetic-database.md):

```powershell
pnpm db:seed:plan
pnpm db:seed
pnpm db:seed:verify --fingerprint
```

Mặc định là bộ preview đầy đủ: 1.000 user, 25 server, 100 channel, 20.000 tin nhắn. Không tự xóa hoặc thay thế dữ liệu đang có; mỗi cấu hình có dataset ID và namespace riêng.

Ví dụ quy mô tùy chọn:

```powershell
pnpm db:seed --accounts 10000 --servers 1000 --messages 1000000
```

Bản lớn theo yêu cầu ban đầu:

```powershell
pnpm db:seed:plan --profile full
pnpm db:seed --profile full
```

`full` đặt mặc định 1 triệu user, 1 triệu server và 100 triệu tin. Nó không bỏ qua preflight: nếu thiếu đĩa, dừng trước khi ghi bảng nghiệp vụ. Dự trù hiện khoảng 94 GiB trống cho cấu hình mặc định; đây là ngân sách ước tính, không phải cam kết kích thước thực tế.

## Các bảng được sinh

| Bảng | Preview | Full mặc định | Ý nghĩa/ràng buộc |
|---|---:|---:|---|
| users | 1.000 | 1.000.000 | Username/email/ID duy nhất, trạng thái và hồ sơ mẫu |
| servers | 25 | 1.000.000 | Owner là user và là thành viên thực sự |
| roles | 100 | 4.000.000 | Owner/Admin/Moderator/Member lấy từ service hiện có |
| channel_categories | 50 | 2.000.000 | Nhóm text và voice thuộc đúng server |
| channels | 100 | 4.000.000 | general, random, staff riêng tư, voice |
| server_members | 1.702 | 9.745.000 | Nhóm thành viên theo kích thước server |
| member_roles | 1.702 | 9.745.000 | Role luôn thuộc cùng server với thành viên |
| channel_role_permissions | 50 | 2.000.000 | Staff cho Admin/Moderator; Member không được cấp quyền riêng |
| messages | 20.000 | 100.000.000 | Có reply, pin, edit, soft-delete và loại tin hệ thống |
| attachments | 800 | 4.000.000 | Metadata ảnh PNG, file TXT, WAV và GIF |
| message_embeds | 400 | 2.000.000 | Tiêu đề, nội dung, màu, URL link preview mẫu |
| message_reactions | 4.000 | 20.000.000 | Người reaction là thành viên hợp lệ, không trùng bộ tin/user/emoji |
| friendships | 2.000 | 2.000.000 | Accepted, pending, blocked; không tự kết bạn với chính mình |
| direct_messages | 5.000 | 5.000.000 | Cặp bạn bè accepted, có reply/edited/deleted/read |
| direct_message_reactions | 1.666 | 1.666.666 | Chỉ sender/receiver của DM được chọn làm người reaction |
| channel_read_states | 1.702 | 9.745.000 | Mốc đọc của thành viên trong channel của server mình |
| server_invites | 25 | 1.000.000 | Creator thuộc server, channel hợp lệ; mã mẫu đã hết hạn/hết lượt |
| refresh_tokens | 1.000 | 1.000.000 | Phiên lịch sử, tất cả revoked |
| password_reset_tokens | 1.000 | 1.000.000 | Hash token, đã sử dụng và hết hạn |
| voice_sessions | 25 | 1.000.000 | Voice channel + phiên revoked + epoch cũ |
| audit_logs | 50 | 2.000.000 | Actor thuộc server; ghi rõ là sự kiện mô phỏng |

`full` tổng cộng **183.901.666 hàng nghiệp vụ**, chưa tính metadata của Prisma/checkpoint. Những trường nullable như avatar, banner hoặc ảnh thumbnail có thể null một cách hợp lệ; “đủ bảng” không có nghĩa bịa URL hay điền mọi cột tùy chọn bằng giá trị không tồn tại.

## Cách phân bố và giữ dữ liệu nhất quán

Server được chia thành nhóm mega/large/medium/small/inactive. Mặc định full có 10/990/99.000/800.000/100.000 server tương ứng, nhận 10%/30%/45%/15%/0% số tin. Mỗi server có một pool thành viên giới hạn: tối đa 10.000/500/50/5/2 user, thay vì chọn mọi tác giả ngẫu nhiên từ toàn hệ thống rồi tạo gần 100 triệu membership.

Tác giả và người reaction được chọn trong pool của server. Kênh staff chỉ chọn Owner/Admin/Moderator. Reply trỏ đến tin trước đó trong cùng channel; DM reply giữ nguyên cặp người tham gia. Reaction trên tin đã soft-delete là dữ liệu lịch sử trước lúc xóa, và API vẫn lọc tin xóa theo logic cũ.

ID, nội dung mẫu và thời gian đều được tính từ seed/cấu hình, không dùng `now()` cho hàng nghiệp vụ. Chọn lại seed hoặc cấu hình tạo dataset ID mới. Bốn role mặc định được lấy bằng `ensureDefaultServerRoles` hiện có; không sửa bitmask hay code phân quyền.

## Tái lập, tiếp tục và kiểm chứng

Ghi theo batch bằng PostgreSQL COPY vào staging rồi INSERT vào bảng thật. Khóa ngoại và trigger giữ nguyên trạng thái bật. Dữ liệu batch và checkpoint được commit trong cùng transaction; nếu bị ngắt, chạy lại **cùng mã nguồn, role contract, seed và cấu hình** để tiếp tục.

Một dataset đã hoàn tất sẽ không tự bị ghi đè khi chạy lại. Nếu người dùng đã chỉnh dữ liệu bằng ứng dụng, dùng snapshot để bảo toàn trạng thái đó; sinh lại chỉ tái tạo dữ liệu seed. Nếu sửa quy tắc generator, cần tăng `version` và giữ phiên bản mã nguồn phù hợp khi tái lập dữ liệu cũ.

```powershell
pnpm db:seed:verify --fingerprint
```

Lệnh này đối chiếu số lượng, membership, role/server, private channel, reply, DM, reaction, timestamp và token lịch sử. `--fingerprint` tính SHA-256 của dữ liệu từng bảng theo khóa chính/cột có thứ tự; có thể mất nhiều thời gian trên bộ full. Metadata checkpoint và account người dùng tạo thêm ngoài namespace seed không nằm trong fingerprint.

Khi seed bằng cấu hình tùy chọn, truyền lại cùng `--accounts`, `--servers`, `--messages`, seed và các tỷ lệ cho lệnh verify. Nếu không truyền, verify kiểm tra bộ preview mặc định.

Đã kiểm thử hai database PostgreSQL độc lập, batch size khác nhau và một lần lỗi giữa chừng: fingerprint của toàn bộ cột ở cả 21 bảng giống nhau sau khi resume. Không khẳng định file PostgreSQL vật lý giống từng byte hoặc hiệu năng 1 triệu request/giây.

[Fingerprint bộ preview tham chiếu](seed-v2-reference.json) chứa cấu hình và SHA-256 của 21 bảng để đối chiếu sau khi sinh lại. Bản tham chiếu dùng Python 3.14.7/PostgreSQL 18.4; giữ cùng mã nguồn và runtime khi cần so sánh chính xác, đặc biệt phần fixture media phụ thuộc thư viện nén.

## Xem dữ liệu trong Bravechat

Kết quả nằm tại `.local/complete-seed/<dataset-id>/report.json`. Sau khi sinh, cấp role Member hiện có cho tài khoản xem thử:

```powershell
pnpm db:lab viewer --dataset DATASET_ID --limit 25
pnpm db:lab studio
```

Đăng nhập bình thường bằng thông tin trong `.local/viewer.json`. Viewer vẫn không có quyền xem staff hoặc quản trị tin người khác. Không tạo owner/admin credential dùng chung, không tạo JWT giả và không vô hiệu hóa OTP/2FA hay session validation. Các user seed có password hash không dùng để đăng nhập; dữ liệu token/voice mẫu không cấp phiên đang hoạt động.

## Attachment và object storage

DB có attachment metadata với object key riêng, MIME, kích thước và các thuộc tính phù hợp. Bộ sinh tạo thêm file PNG/TXT/WAV/GIF thật ở `media-fixtures/` trong thư mục report, với kích thước khớp metadata. Các object key **chưa được upload** lên R2/MinIO/S3. Muốn tải file qua app cần đưa file fixture tương ứng vào object key trong bảng attachments bằng object storage đang cấu hình. Không có thay đổi để bỏ qua kiểm tra quyền download/presign.

Embeds được lưu trong database; việc trình bày các trường tùy chọn vẫn phụ thuộc phần API/UI hiện có. Bộ sinh này không tự bổ sung renderer hay dịch vụ object storage mới.

## Kiểm thử

```powershell
python scripts/test_synthetic_dataset.py -v
python scripts/test_seed_database.py -v
node scripts/test-complete-seed-api.mjs DATASET_ID
pnpm test:security
```

Test PostgreSQL tạo database UUID tạm riêng và chỉ dọn database fixture của nó. File dữ liệu, media fixture, mật khẩu viewer và report local vẫn được loại khỏi Git.
