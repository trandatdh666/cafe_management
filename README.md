# ☕ Cafe Manager

Website quản lý quán cà phê viết bằng Flask: khách tự gọi món tại bàn, nhân viên nhận đơn theo thời gian thực, quản lý thực đơn, nhân sự và doanh thu.

## Tính năng

**Khách hàng** (không cần đăng nhập)
- Trang chủ giới thiệu quán và món bán chạy.
- Thực đơn theo nhóm, tìm kiếm, giỏ hàng (lưu trên thiết bị), ghi chú cho đơn.
- Link theo bàn cho mã QR: `/menu?table=5`.
- Trợ lý gợi ý món theo khẩu vị (“mát, ít ngọt”, “cần tỉnh táo”…), không phân biệt dấu.
- Theo dõi trạng thái đơn theo thời gian thực qua link bí mật `/order/<mã>`; sửa/huỷ khi quán chưa pha chế.
- Nhắn tin trực tiếp với nhân viên theo số bàn.

**Nhân viên**
- Dashboard: doanh thu hôm nay (so với hôm qua), biểu đồ doanh thu 7/14/30 ngày, top món bán chạy, bảng đơn đang xử lý tự cập nhật và có âm báo đơn mới.
- POS gọi món nhanh bằng thao tác chạm.
- Quy trình đơn: *Chờ xác nhận → Đang pha chế → Đã phục vụ → Đã thanh toán* (hoặc *Đã huỷ*).
- Danh sách đơn có lọc theo trạng thái / bàn / ngày, phân trang.
- Hoá đơn PDF tiếng Việt có dấu.
- Chat với từng bàn, lưu lịch sử.

**Quản lý** (tài khoản vai trò *Quản lý*; đăng nhập xong vào thẳng **Trang quản lý** `/manage`)
- Báo cáo theo khoảng ngày: hôm nay / hôm qua / 7 ngày / 30 ngày / tháng này / tháng trước / tuỳ chọn.
- Doanh thu (so với kỳ trước), số đơn, giá trị TB, món đã bán, tỉ lệ huỷ; biểu đồ theo ngày và theo giờ;
  tỉ trọng theo nhóm món; top 10 món; doanh thu theo người tạo đơn (nhân viên / khách tự gọi QR).
- Xuất danh sách đơn ra Excel (CSV), in báo cáo.
- Nhân viên thường chỉ xem được **doanh thu của ngày hôm nay** (menu **Doanh thu hôm nay** `/reports/daily`):
  danh sách đơn đã thanh toán, theo nhóm món, món bán chạy, **Xuất file doanh thu** (CSV) và in để chốt ca.
  Không xem được ngày khác, tổng doanh thu hay báo cáo nhiều ngày; quản lý xem được mọi ngày (`?date=YYYY-MM-DD`).

**Quản lý** – các trang quản trị
- Thực đơn: thêm/sửa/xoá, mô tả, bật/tắt “tạm hết”.
- Nhân viên: thêm/sửa/xoá, số điện thoại, tổng quỹ lương.
- Tài khoản đăng nhập: tạo, phân quyền admin/staff, khoá, đặt lại mật khẩu.

**Bảo mật**: mật khẩu hash (scrypt), chống CSRF cho mọi form/API, giới hạn đăng nhập sai (5 lần / 5 phút), phân quyền theo vai trò, link đơn của khách không đoán được, mọi thao tác thay đổi dữ liệu đều dùng POST, `SECRET_KEY` tự sinh.

## Cài đặt & chạy

Yêu cầu Python 3.10+.

```bash
python -m venv .venv
# Windows
.venv\Scripts\activate
# macOS / Linux
source .venv/bin/activate

pip install -r requirements.txt
cp .env.example .env          # tuỳ chọn: tên quán, địa chỉ, số bàn, DATABASE_URL…
python app/run.py
```

Trên Windows có thể **bấm đúp `start.bat`**: lần đầu tự tạo `.venv` và cài thư viện, sau đó khởi động server.

### Hai chế độ chạy

| Lệnh | Dùng khi | Đặc điểm |
|------|----------|----------|
| `python app/run.py` | **Mở quán thật** | Server gevent ổn định, không tự khởi động lại, nghe trên mọi địa chỉ mạng để điện thoại khách vào được. In ra địa chỉ LAN (vd. `http://192.168.1.17:5000`). |
| `python app/run.py --dev` | Sửa code | Debug + tự tải lại khi lưu file (**mỗi lần tải lại, mọi kết nối realtime bị ngắt**), chỉ truy cập từ máy này. |

Để không bị lỗi / mất kết nối:
- Chỉ chạy **một** server tại một thời điểm, luôn dùng `python app/run.py` khi phục vụ khách.
- Lần đầu chạy, Windows hỏi tường lửa → chọn **Allow / Cho phép** (mạng Private), nếu không điện thoại sẽ không vào được.
- Khách dùng **địa chỉ LAN** server in ra (không phải `127.0.0.1`) và phải chung Wi-Fi với máy chạy server.
- **Mã QR từng bàn:** đăng nhập → menu **Mã QR bàn** → **In tất cả** (A4, 6 bàn/trang) hoặc *In riêng* / *Tải SVG* từng bàn.
  Mã tự dùng IP LAN của máy chủ (`http://<ip-LAN>:5000/menu?table=<số bàn>`); có thể sửa địa chỉ ngay trên trang
  hoặc đặt cố định bằng `PUBLIC_BASE_URL` trong `.env` (vd. khi có tên miền). Số bàn lấy từ `TABLE_COUNT`.
- Đặt IP tĩnh cho máy chạy server (hoặc giữ IP trong router) để mã QR không bị đổi; tắt chế độ ngủ của máy.
- Nếu mạng chập chờn, trang tự hiện “Mất kết nối – đang thử kết nối lại…” và khi có mạng lại sẽ tự đồng bộ đơn và tin nhắn bị lỡ, không cần tải lại trang.
- Thư viện Socket.IO và Chart.js đã đi kèm trong `app/static/vendor`, nên vẫn chạy được khi quán không có internet.

Mở http://127.0.0.1:5000

| Tài khoản demo | Mật khẩu   | Vai trò    |
|----------------|------------|------------|
| `admin`        | `admin123` | Quản trị   |
| `staff`        | `staff123` | Nhân viên  |

> Hãy đổi mật khẩu ngay sau khi triển khai (menu **Đổi mật khẩu** hoặc trang **Tài khoản**).

### Lệnh hữu ích

```bash
flask --app app seed            # XOÁ dữ liệu và nạp lại dữ liệu mẫu (có hỏi xác nhận)
flask --app app create-admin ten_dang_nhap   # tạo / đặt lại mật khẩu tài khoản quản trị
python -m pytest -q             # chạy test (cần: pip install -r requirements-dev.txt)
```

## Cơ sở dữ liệu

- Mặc định SQLite tại `instance/cafe_management.db`.
- MySQL: tạo database rỗng (`utf8mb4`) rồi đặt
  `DATABASE_URL=mysql+pymysql://user:pass@localhost:3306/cafe_db?charset=utf8mb4`.
- Bảng và cột mới được **tự tạo / nâng cấp** khi khởi động (`app/migrations.py`), dữ liệu cũ được giữ nguyên:
  mật khẩu cũ được hash, tài khoản trùng được gộp, đơn cũ được gán mã bí mật và giá bán.
  `app/database.sql` là lược đồ tham khảo.

## Cấu trúc

```
app/
  __init__.py        create_app, cấu hình template, lệnh CLI
  config.py          cấu hình (đọc từ biến môi trường / .env)
  security.py        CSRF, đăng nhập, phân quyền
  migrations.py      nâng cấp CSDL cũ
  seed.py            dữ liệu mẫu
  models/            User, Employee, Product, Order, OrderDetail, ChatMessage
  services/          nghiệp vụ đơn hàng, thống kê, gợi ý món, hoá đơn PDF
  controllers/       public, auth, admin, order, customer, chat (+ Socket.IO)
  templates/         base, staff/*, customer/*, errors/*
  static/            css/style.css, js/app.js
tests/               pytest
```

## Triển khai thực tế

- Đặt `SECRET_KEY` cố định; `SESSION_COOKIE_SECURE=1` khi chạy sau HTTPS.
- `python app/run.py` (gevent) đủ cho một quán trong mạng nội bộ, kể cả trên Windows.
- Đưa lên Internet (Linux): chạy sau reverse proxy (nginx) có chuyển tiếp WebSocket, **chỉ 1 worker**
  (Socket.IO cần 1 tiến trình nếu không có message queue):
  `SOCKETIO_ASYNC_MODE=gevent gunicorn -k gevent -w 1 -b 127.0.0.1:5000 "app:create_app()"`.
