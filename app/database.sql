-- Cafe Manager – MySQL schema (tham khảo).
--
-- Ứng dụng TỰ tạo bảng và nâng cấp cột khi khởi động (db.create_all + app/migrations.py),
-- nên thông thường bạn chỉ cần tạo database rỗng rồi đặt:
--   DATABASE_URL=mysql+pymysql://user:pass@localhost:3306/cafe_db?charset=utf8mb4
-- Dữ liệu mẫu (tài khoản admin/admin123, thực đơn, nhân viên) được nạp tự động khi CSDL trống,
-- hoặc chạy lại bằng: flask --app app seed --yes
-- Mật khẩu được lưu dạng hash nên KHÔNG chèn tài khoản bằng SQL thuần.

CREATE DATABASE IF NOT EXISTS cafe_db
  CHARACTER SET utf8mb4
  COLLATE utf8mb4_unicode_ci;
USE cafe_db;

CREATE TABLE IF NOT EXISTS `user` (
  id INT AUTO_INCREMENT PRIMARY KEY,
  username VARCHAR(50) NOT NULL UNIQUE,
  password VARCHAR(255) NOT NULL,
  role VARCHAR(20) NOT NULL DEFAULT 'staff',
  full_name VARCHAR(100),
  is_active BOOLEAN NOT NULL DEFAULT 1,
  created_at DATETIME
);

CREATE TABLE IF NOT EXISTS employee (
  id INT AUTO_INCREMENT PRIMARY KEY,
  name VARCHAR(100) NOT NULL,
  role VARCHAR(50) NOT NULL,
  salary FLOAT NOT NULL DEFAULT 0,
  phone VARCHAR(20),
  created_at DATETIME
);

CREATE TABLE IF NOT EXISTS product (
  id INT AUTO_INCREMENT PRIMARY KEY,
  name VARCHAR(100) NOT NULL UNIQUE,
  price FLOAT NOT NULL DEFAULT 0,
  category VARCHAR(50) DEFAULT 'Khác',
  description VARCHAR(255),
  is_available BOOLEAN NOT NULL DEFAULT 1,
  created_at DATETIME
);

CREATE TABLE IF NOT EXISTS `order` (
  id INT AUTO_INCREMENT PRIMARY KEY,
  table_id INT NOT NULL,
  total_price FLOAT NOT NULL DEFAULT 0,
  status VARCHAR(50) NOT NULL DEFAULT 'pending',  -- pending | preparing | served | paid | cancelled
  note VARCHAR(255),
  source VARCHAR(20) DEFAULT 'staff',             -- staff | customer
  created_by VARCHAR(50),
  public_code VARCHAR(32) UNIQUE,                 -- mã bí mật dùng trong link cho khách
  created_at DATETIME,
  updated_at DATETIME,
  paid_at DATETIME,
  INDEX ix_order_created_at (created_at)
);

CREATE TABLE IF NOT EXISTS order_detail (
  id INT AUTO_INCREMENT PRIMARY KEY,
  order_id INT NOT NULL,
  product_id INT NOT NULL,
  quantity INT NOT NULL DEFAULT 1,
  unit_price FLOAT NOT NULL DEFAULT 0,            -- giá tại thời điểm bán
  CONSTRAINT fk_order_detail_order FOREIGN KEY (order_id) REFERENCES `order`(id)
    ON DELETE CASCADE ON UPDATE CASCADE,
  CONSTRAINT fk_order_detail_product FOREIGN KEY (product_id) REFERENCES product(id)
    ON DELETE RESTRICT ON UPDATE CASCADE
);

CREATE TABLE IF NOT EXISTS chat_message (
  id INT AUTO_INCREMENT PRIMARY KEY,
  table_id INT NOT NULL,
  sender VARCHAR(100) NOT NULL,
  message VARCHAR(1000) NOT NULL,
  from_staff BOOLEAN NOT NULL DEFAULT 0,
  created_at DATETIME,
  INDEX ix_chat_message_table_id (table_id),
  INDEX ix_chat_message_created_at (created_at)
);
