"""Demo data used for a fresh database (and the `flask seed` command)."""
import random
from datetime import datetime, timedelta

from app import db
from app.models import ChatMessage, Employee, Order, OrderDetail, Product, User

DEMO_USERS = [
    ("admin", "admin123", "admin", "Quản trị viên"),
    ("staff", "staff123", "staff", "Nhân viên ca sáng"),
    ("cashier", "cashier123", "staff", "Thu ngân"),
]

DEMO_EMPLOYEES = [
    ("Nguyễn Văn An", "Quản lý", 15000000, "0901 234 567"),
    ("Trần Thị Bình", "Thu ngân", 9000000, "0902 345 678"),
    ("Lê Văn Cường", "Pha chế", 10000000, "0903 456 789"),
    ("Phạm Thị Dung", "Phục vụ", 8000000, "0904 567 890"),
    ("Hoàng Văn Em", "Phục vụ", 8000000, "0905 678 901"),
]

DEMO_PRODUCTS = [
    ("Cà phê đen", 25000, "Cà phê", "Robusta rang mộc, đậm vị, pha phin truyền thống"),
    ("Cà phê sữa", 30000, "Cà phê", "Cà phê phin với sữa đặc, ngọt dịu"),
    ("Bạc xỉu", 35000, "Cà phê", "Nhiều sữa, ít cà phê, béo thơm"),
    ("Cappuccino", 45000, "Cà phê", "Espresso cùng lớp bọt sữa mịn"),
    ("Latte", 50000, "Cà phê", "Espresso và sữa tươi đánh nóng"),
    ("Cà phê muối", 39000, "Cà phê", "Lớp kem muối mặn nhẹ trên nền cà phê đậm"),
    ("Trà đào cam sả", 39000, "Trà", "Thanh mát, chua ngọt, thơm mùi sả"),
    ("Trà vải", 35000, "Trà", "Trà xanh với vải ngâm, ít ngọt"),
    ("Trà sữa trân châu", 42000, "Trà sữa", "Trà đen, sữa tươi và trân châu đường đen"),
    ("Trà sữa matcha", 45000, "Trà sữa", "Matcha Nhật Bản béo nhẹ"),
    ("Sinh tố bơ", 48000, "Đá xay", "Bơ sáp xay cùng sữa đặc"),
    ("Cookie đá xay", 52000, "Đá xay", "Socola, bánh quy và kem tươi"),
    ("Nước ép cam", 40000, "Nước ép", "Cam vắt tươi, không đường"),
    ("Bánh tiramisu", 55000, "Bánh", "Bánh mềm vị cà phê và mascarpone"),
    ("Bánh croissant", 35000, "Bánh", "Bánh sừng bò bơ Pháp nướng giòn"),
]


def seed_demo_data(with_orders=True):
    for username, password, role, full_name in DEMO_USERS:
        user = User(username=username, role=role, full_name=full_name, is_active=True)
        user.set_password(password)
        db.session.add(user)

    for name, role, salary, phone in DEMO_EMPLOYEES:
        db.session.add(Employee(name=name, role=role, salary=salary, phone=phone))

    products = []
    for name, price, category, description in DEMO_PRODUCTS:
        product = Product(name=name, price=price, category=category, description=description)
        db.session.add(product)
        products.append(product)
    db.session.flush()

    if with_orders:
        _seed_orders(products)
    db.session.commit()


def _seed_orders(products):
    rng = random.Random(42)
    now = datetime.now().replace(second=0, microsecond=0)
    popular = products[:3] + products[6:9]

    for days_ago in range(13, -1, -1):
        for _ in range(rng.randint(4, 9)):
            created = (now - timedelta(days=days_ago)).replace(
                hour=rng.randint(7, 21), minute=rng.randint(0, 59)
            )
            if created > now:
                created = now - timedelta(minutes=rng.randint(5, 90))
            order = Order(
                table_id=rng.randint(1, 12),
                status="paid",
                source=rng.choice(["staff", "customer"]),
                created_by="staff",
                created_at=created,
                updated_at=created,
                paid_at=created + timedelta(minutes=rng.randint(10, 50)),
            )
            for product in rng.sample(popular + products, k=rng.randint(1, 3)):
                order.details.append(
                    OrderDetail(product=product, quantity=rng.randint(1, 3), unit_price=product.price)
                )
            order.recalculate_total()
            db.session.add(order)

    # A few live orders so the dashboard has something to work with.
    for table_id, status, minutes_ago in [(3, "pending", 4), (5, "preparing", 12), (8, "served", 25)]:
        created = now - timedelta(minutes=minutes_ago)
        order = Order(
            table_id=table_id,
            status=status,
            source="customer",
            created_at=created,
            updated_at=created,
        )
        for product in rng.sample(products, k=2):
            order.details.append(OrderDetail(product=product, quantity=1, unit_price=product.price))
        order.recalculate_total()
        db.session.add(order)

    db.session.add(ChatMessage(table_id=3, sender="Bàn 3", message="Cho mình xin thêm đá nhé!"))
    db.session.add(
        ChatMessage(table_id=3, sender="Nhân viên ca sáng", message="Dạ, nhân viên mang ra ngay ạ.", from_staff=True)
    )


def reset_database():
    db.drop_all()
    db.create_all()
    seed_demo_data()
