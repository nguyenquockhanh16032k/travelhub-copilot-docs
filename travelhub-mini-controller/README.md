# TravelHub Mini Docker Controller

Dashboard HTML + Python, chỉ chạy **trên máy của bạn**. Bấm nút để build/check Local, build Public, khởi chạy User Quick Tunnel công khai và Admin Quick Tunnel có email OTP, xem URL và Docker log, backup và dừng ứng dụng.

## Chạy cực nhanh sau git pull

Từ terminal Ubuntu WSL:

```bash
cd /mnt/c/Users/Khanh/Desktop/ANY/travelhub-copilot-docs/travelhub-mini-controller
python3 server.py
```

Mở trình duyệt Windows: **http://localhost:8765**

Không cần `pip install`, không cần copy ZIP, không cần gõ các lệnh Docker dài. **Dừng panel:** Ctrl+C trong terminal đã chạy Python.

## Chuẩn bị một lần

- Có Docker daemon + Docker Compose V2; mở project trên Ubuntu WSL.
- Thư mục gốc TravelHub có `docker-compose.yml`, `docker-compose.pc-tunnel.yml`, `.env` và `.env.tunnel`.
- Nếu chưa có `.env.tunnel`, từ **root project** chạy `cp .env.tunnel.example .env.tunnel`. Quick Tunnel không cần token Named Tunnel. Không commit các file `.env*` chứa secrets.
- Đặt JWT secret production mạnh; database đã có migrations đúng, backup dữ liệu trước khi deploy.
- Dùng dữ liệu TEST. Không public khi còn thiếu giới hạn bảo mật ứng dụng.

## Nút trên giao diện

| Nút | Chức năng |
| --- | --- |
| Build & Run Local | Docker Compose dev: User :5173, Admin :5174, Backend :8000 và DB |
| Stop Local UI | Dừng Vite User/Admin, không xóa DB |
| Build & Run Public | Docker Compose overlay build Nginx User :8080 và Admin :8081 (port container nội bộ) |
| Check | Compose config, container ps, backend /health, HTML và API /api/v1/tours |
| Live Runtime / Docker Logs | Đọc trạng thái và log thật từ Docker, kể cả Cloudflare Tunnel khởi động thủ công trong WSL; URL sẽ hiện khi container đang chạy |
| Public User / Admin | User không OTP, Admin có OTP bằng `--allowed-mail` |
| Stop Tunnel / Stop Public | Dừng Tunnel và container Nginx; không xóa dữ liệu |
| Backup PostgreSQL | Sao lưu `pg_dump -Fc` vào `backups/` (được ignore bởi Git) |
| Stop All App | Dừng các container nhưng **không xóa PostgreSQL volume** |

## Bảo mật

Dashboard là công cụ đặc quyền vì có quyền gọi Docker. Chỉ lắng nghe ở `127.0.0.1:8765`, kiểm tra Host/Origin và token phiên. **Tuyệt đối không expose cổng 8765 ra LAN, Internet hoặc Cloudflare**, và không chạy controller trên VPS công khai. Không đặt Docker socket ra Internet.

Tunnel dùng email mặc định `nguyenquockhanh16032k@gmail.com`. Có thể đổi bằng biến môi trường `TRAVELHUB_ALLOWED_EMAIL` khi khởi động Python. Đối với Admin, bạn **phải xác nhận OTP thực sự được yêu cầu**, thử email không cho phép từ thiết bị khác, sau đó đăng nhập TravelHub bằng tài khoản riêng. Email OTP không tự cấp vai trò SUPER_ADMIN.

URL User công khai KHÔNG có OTP; Nginx User chỉ cho phép các API phía khách (danh mục, bài viết, tìm tour, booking khách và xác thực khách); các API quản trị chỉ qua Admin hostname được OTP bảo vệ. Hãy kiểm tra OTP Admin bằng một thiết bị ngoài mạng và đảm bảo API `/api/v1/admin/tours` trên User hostname trả 404.

Hai tunnel có tên Docker cố định `travelhub-quick-user` và `travelhub-quick-admin`. Nếu đóng Python bất ngờ khi tunnel còn sống, xem `docker ps -a --filter name=travelhub-quick-` rồi dừng container bằng `docker stop travelhub-quick-user travelhub-quick-admin` khi cần. Không dùng `docker compose down -v`.

Logs nội bộ nằm tại `runtime-logs/`, không đưa lên Git. Backup nằm ở `../backups/`, cần sao chép ra ổ khác và thử phục hồi định kỳ.

## Khi có lỗi

- `public-web/admin-web Restarting`: xem `docker compose -f docker-compose.yml -f docker-compose.pc-tunnel.yml logs --tail=60 public-web admin-web`.
- API 500: xem `logs --tail=100 backend`, kiểm tra `alembic current` và `alembic heads`; không chạy migration khi chưa backup.
- Không thấy URL: kiểm tra log hiển thị ở dashboard, trạng thái Docker/network. Nếu CLI báo không hỗ trợ `--allowed-mail`, **không bỏ cờ và public không bảo vệ**.
- Lệnh `Build Public` có thể recreate backend, không chạy khi có người đang thực hiện booking.
- Mọi thao tác điều khiển Docker trên PC vẫn cần được kiểm thử thực tế; GitHub CI không thể xác nhận Cloudflare OTP trên máy bạn.

## Xem log và URL Tunnel tạo bằng WSL

Nếu bạn khởi động Cloudflare trực tiếp từ WSL bằng `docker compose run -d --rm --name travelhub-quick-user ...`, **Mini App vẫn thấy nó**. Mini App đọc `docker ps` và `docker logs` của container theo tên cố định, không dựa vào tiến trình do Python tạo.

Trong dashboard, mục **Cloudflare User/Admin** hiển thị URL hiện hành, còn mục **Docker Logs** cho phép chọn Tunnel User, Tunnel Admin, Backend, User Nginx, Admin Nginx hoặc PostgreSQL để xem các dòng log gần nhất và tự cập nhật sau 10 giây. Không cần bấm lại `Public User` nếu WSL đã chạy Tunnel.

Cần kết nối Docker daemon từ WSL; dashboard chỉ đọc log các container/dịch vụ trong allowlist, không chạy lệnh Docker tùy ý từ trình duyệt. Nếu URL không xuất hiện, chạy `docker logs --tail 120 travelhub-quick-user` trong WSL. **Đọc log không chứng minh website đã mở được từ mạng ngoài**: hãy kiểm tra URL qua điện thoại 4G/5G và xác nhận OTP Admin.
