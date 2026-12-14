# Kết nối bộ dữ liệu SQLite vào Bravechat

Để sinh dữ liệu cho toàn bộ 21 bảng thay vì chỉ chuyển tin nhắn từ SQLite, xem [bộ sinh đầy đủ phiên bản 2](complete-database-generator.md). Phần dưới mô tả luồng import phiên bản 1, vẫn được giữ để dùng lại bộ SQLite 100 triệu tin.

## Trạng thái đã thực hiện

Bravechat dùng PostgreSQL/Prisma. File SQLite `discord-local/data/discord.sqlite3` chứa 100 triệu tin không thể đặt thẳng vào `DATABASE_URL`: schema nguồn thiếu các quan hệ user, ownership, membership, role và các trường mà API cần.

Đã bổ sung công cụ **chuyển dữ liệu** sang đúng schema PostgreSQL của dự án. Backend sau chuyển đổi đọc/ghi PostgreSQL; không đọc SQLite trực tiếp và không đồng bộ hai chiều tự động. SQLite nguồn chỉ mở ở chế độ read-only.

Trên máy hiện tại đã dựng database `bravechat_lab` tại `127.0.0.1:55432`, nhập **61.422 tin**, **38.513 tác giả**, **15 server/channel** đại diện cho năm nhóm hoạt động. Mỗi nhóm lấy 3 server; mỗi channel nhập tối đa 10.000 tin cũ nhất. Không gọi đây là bản đã nhập đủ 100 triệu tin. Có thêm tài khoản xem thử riêng ngoài các tác giả mô phỏng.

Kết quả đo mẫu dự báo PostgreSQL đầy đủ khoảng **72 GiB**, cần khoảng **94 GiB trống** gồm dự phòng. Máy chỉ còn khoảng **36 GiB** trên ổ chứa PostgreSQL, nên chưa thực hiện nhập toàn bộ. Đây là ước tính, có thể thay đổi theo nội dung/index; không phải giới hạn dung lượng tuyệt đối. Bộ SQLite 100 triệu tin vẫn được giữ nguyên.

Báo cáo local, không đưa lên Git:

- `.local/import-report.json`: tiến độ và số lượng nhập.
- `.local/full-import-plan.json`: dung lượng đo mẫu và ước tính bản đầy đủ.
- `.local/integration-report.json`: kết quả kiểm tra API thật.
- `.local/web-integration-report.json` và `.local/screenshots/synthetic-chat.png`: kết quả đăng nhập/hiển thị bằng trình duyệt thật chạy headless.
- `.local/viewer.json`: thông tin đăng nhập xem thử, chứa mật khẩu ngẫu nhiên; giữ riêng trên máy.

## Khởi chạy trên Windows

Yêu cầu: Node 22/24, pnpm, Python 3.10+ và PostgreSQL native. Bộ driver Python đã được cài riêng ở `.local/python-deps` trên máy hiện tại; khi mang sang máy mới cần cài lại. PostgreSQL đang cài ở `C:/Program Files/PostgreSQL/18/bin`; có thể đặt `POSTGRES_BIN` nếu dùng đường dẫn khác.

```powershell
pnpm install --frozen-lockfile
python -m pip install --target .local/python-deps -r scripts/requirements-lab.txt
pnpm db:lab prepare
```

Database sinh sẵn, PostgreSQL data directory và credential local không nằm trong Git. Sau khi clone, sinh bộ nguồn bằng `python discord-local/generate.py` (mặc định 100 triệu tin), hoặc dùng bộ nhỏ: `python discord-local/generate.py --servers 1000 --accounts 1000 --messages 100000`. Không đổi quy mô trên cùng file đã có; chọn `--db` khác nếu cần. Importer dùng `discord-local/data/discord.sqlite3`, có thể chỉ định `--source PATH`; trong workspace cũ nó cũng nhận ra file ở thư mục `../discord-local/data/discord.sqlite3`.

Launcher tạo `.env.lab` với credential ngẫu nhiên, không sửa `.env` thường dùng. Cấu hình lab chỉ cho localhost, database tên `bravechat_lab*`, backend development, không tự kết nối dịch vụ email/R2/LiveKit bên ngoài. Các tính năng phụ thuộc dịch vụ đó cần được cấu hình riêng nếu muốn thử.

Trong các terminal riêng:

```powershell
pnpm db:lab api
pnpm db:lab web
```

- Web: <http://localhost:3100>
- API: <http://localhost:4100>

Trong môi trường chạy lệnh tự dọn tiến trình con khi lệnh kết thúc, dùng một terminal giữ PostgreSQL foreground: `pnpm db:lab postgres`. Nếu PostgreSQL đã chạy thì không khởi động thêm. Khi dùng terminal Windows thông thường, `prepare` đã gọi helper khởi động PostgreSQL nền của dự án.

Tạo hoặc bổ sung quyền Member cho tài khoản xem thử trên tối đa 15 server đã nhập:

```powershell
pnpm db:lab viewer
```

Đọc email/mật khẩu trong `.local/viewer.json`, rồi đăng nhập qua luồng đăng nhập bình thường của ứng dụng. Công cụ này không đặt tài khoản thành owner/admin, không vô hiệu hóa OTP/2FA và không tạo phiên đăng nhập thay cho người dùng. Các tài khoản tác giả mô phỏng không có mật khẩu chung để đăng nhập; hash của chúng được tạo từ một secret ngẫu nhiên đã bỏ đi.

## Quản lý database bằng giao diện

```powershell
pnpm db:lab studio
```

Prisma Studio mở ở <http://127.0.0.1:5555>, có thể xem user, server, channel, message, member và role theo schema thật. Studio kết nối database trực tiếp bằng credential local, **không phải trang quản trị có RBAC của ứng dụng**. Chỉ dùng trên máy phát triển; đừng mở port này ra Internet hoặc sửa role/quyền để vượt qua lỗi truy cập của app.

Với database thường dùng của dự án, có thể dùng `pnpm db:studio` sau khi đặt đúng `DATABASE_URL`. Lệnh này không tự chuyển sang `.env.lab`.

## Nhập dữ liệu

Đo dung lượng trước:

```powershell
pnpm db:lab plan
```

Nhập mẫu như bản hiện tại:

```powershell
pnpm db:lab import
```

Nhập mẫu khác, vào cùng bộ nguồn và database lab:

```powershell
pnpm db:lab import --per-tier 5 --per-channel 20000
```

Nhập toàn bộ khi có đủ đĩa:

```powershell
pnpm db:lab import --full
```

`--full` chạy preflight và từ chối nếu dung lượng dự phòng không đủ. Không có cờ bỏ qua bảo vệ dung lượng. Với bộ dữ liệu này, tác giả được phân ngẫu nhiên trên nhiều server nên số membership dự kiến khoảng **84,9 triệu**, gần bằng số tin; quan hệ và index này chiếm nhiều đĩa ngoài bảng messages.

Mỗi batch giữ nguyên constraint/foreign key, nhập account → membership → role assignment → message. Commit dữ liệu và checkpoint trong cùng transaction; chạy lại đúng config sẽ tiếp tục và không nhân đôi tin. Bản full cũng nhập các account chưa viết tin và server chưa có tin. Một run đã `ready` sẽ không ghi đè các tin người dùng đã sửa trong Bravechat.

Nếu AI sửa nội dung SQLite **sau khi** một run đã hoàn tất, lệnh trên không tự cập nhật lại nội dung PostgreSQL. Dùng database lab mới để nhập snapshot mới, hoặc gửi/cập nhật nội dung qua API Bravechat với tài khoản có quyền. Bản này chưa có CDC hay đồng bộ hai chiều.

Quy tắc chuyển đổi:

- ID 64 bit → chuỗi thập phân, tránh mất chính xác khi qua JavaScript.
- Snowflake → `createdAt`; trường `edited_at_ms` → `editedAt`/`isEdited`.
- User có username/email mô phỏng, trạng thái và flags theo default của schema.
- Mỗi server có owner thực sự là thành viên; channel thuộc category chuẩn.
- Các tác giả có membership, owner được Owner role, tác giả còn lại nhận Member role.
- Bốn role mặc định được lấy bằng cách chạy `ensureDefaultServerRoles` hiện có với adapter ghi nhận template; không sao chép bitmask bằng tay.
- Không tạo nội dung attachment/reaction/reply giả nếu nguồn không có.

## Những thay đổi trong dự án

- Thêm launcher lab, importer, tài khoản xem thử và test tích hợp.
- Thay index tin nhắn `(channel_id, created_at)` bằng `(channel_id, is_deleted, created_at, id)` để khớp truy vấn lịch sử và cursor hiện có.
- Không sửa mã trong `apps/api/src`, `apps/web/src` hoặc `packages/shared`: xác thực, RBAC, kênh riêng, moderation, rate limit, session, OTP/2FA và bảo mật upload vẫn dùng implementation của dự án.
- Không push lên GitHub và không thay đổi hệ thống đang triển khai.

## Kiểm thử

```powershell
pnpm test:security
node scripts/test-synthetic-integration.mjs
python scripts/test_import_synthetic.py -v
node scripts/test-lab-web.mjs
pnpm type-check
pnpm lint
pnpm --filter @discord-clone/web test
```

Test tích hợp cần PostgreSQL và API lab đang chạy. Nó dùng session thật, kiểm tra dữ liệu đã nhập, phân trang, nonce, sửa/xóa, nonmember, tác giả khác, private channel và moderator; fixture được dọn sau khi test. Không dùng kết quả này để khẳng định 1 triệu request/giây.

Test Python dựng database nhỏ tên UUID riêng để thử nhập full, rollback và resume, rồi chỉ xóa database fixture đó. Test web cần frontend lab và Edge (hoặc đặt `CHROME_PATH`), dùng profile tạm để đăng nhập qua form thật và kiểm tra tin đã nhập hiển thị trong chat.

Dừng PostgreSQL lab khi không dùng:

```powershell
pnpm db:lab stop
```

Dừng web/API/Studio bằng Ctrl+C ở terminal tương ứng. Không xóa `.local/pgdata` nếu muốn giữ dữ liệu và chạy tiếp lần sau.
