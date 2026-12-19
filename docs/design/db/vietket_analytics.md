# Thiết kế database `vietket_analytics`

- **Schema:** `public`
- **Mục đích:** 15 bảng dữ liệu nghiệp vụ Việt Kết; nguồn cho công cụ SQL chỉ đọc của Analytics Agent.
- **Quy tắc:** không cascade xóa nghiệp vụ; FK dùng `ON UPDATE CASCADE`, `ON DELETE RESTRICT`. Timestamp giữ `TIMESTAMP WITHOUT TIME ZONE` theo schema nguồn.
- **Tiền:** VND nguyên dùng `BIGINT`; mã điện thoại/mã bưu chính là chuỗi. Không đặt UNIQUE cho `customer_unique_id`, `reviews.review_id` riêng lẻ hoặc `payments.order_id` riêng lẻ.

## Bảng và grain

| Bảng | Một dòng đại diện | Khóa/quan hệ chính |
|---|---|---|
| `regions` | Một miền kinh doanh | PK `region_id`; tên miền UNIQUE |
| `provinces` | Một tỉnh/thành ánh xạ | PK `province_id`; FK `region_id` → regions; UNIQUE `(province_name, region_id)` |
| `channels` | Một kênh bán | PK `channel_id`; `channel_name` UNIQUE |
| `categories` | Một danh mục sản phẩm | PK `category_id` |
| `customers` | Một bản ghi khách hàng | PK `customer_id`; FK `province_id` |
| `sellers` | Một nhà bán | PK `seller_id`; FK `province_id` |
| `products` | Một sản phẩm | PK `product_id`; FK `category_id` |
| `orders` | Một đơn hàng | PK `order_id`; FK khách hàng, kênh, tỉnh, miền |
| `order_items` | Một dòng hàng trong đơn | PK ghép `(order_id, order_item_id)`; FK đơn, sản phẩm, nhà bán |
| `payments` | Một lần thanh toán trong đơn | PK ghép `(order_id, payment_sequential)`; FK đơn |
| `reviews` | Một đánh giá gắn với đơn | PK ghép `(review_id, order_id)`; FK đơn |
| `promotions` | Một chương trình khuyến mãi | PK `promotion_id`; giảm giá trong `[0,1]` |
| `order_promotions` | Một liên kết đơn-khuyến mãi | PK ghép `(order_id, promotion_id)`; FK đơn và khuyến mãi |
| `employees` | Một nhân viên mô phỏng | PK `employee_id`; FK tỉnh; lương không âm nếu có |
| `business_events` | Một sự kiện kinh doanh | PK `event_id`; FK miền, kênh, khuyến mãi |

## Constraint quan trọng

- `order_items.order_item_id` và `payments.payment_sequential` phải dương.
- Giá, phí vận chuyển, giá trị thanh toán, hoàn tiền và lương không âm.
- `reviews.review_score` là NULL hoặc từ 1 đến 5.
- `orders.order_status` bị giới hạn trong tập trạng thái khai báo SQL. Nếu CSV có trạng thái khác, cần đối chiếu dataset trước khi nạp.
- `business_events.event_type` chỉ nhận `operation`, `promotion`, `logistics`.
- `products` giữ tên cột nguồn `product_name_lenght`; cột tiếng Anh danh mục được đặt `product_category_name_english` để tránh lỗi xuống dòng trong bản PDF. Cần xác nhận tên chính xác trong CSV trước khi nạp.

## Index

| Index | Cột | Mục đích |
|---|---|---|
| `ix_provinces_region_id` | `provinces(region_id)` | Join tỉnh-miền |
| `ix_customers_province_id`, `ix_sellers_province_id` | `province_id` | Lọc theo địa lý |
| `ix_products_category_id` | `category_id` | Join danh mục |
| `ix_orders_customer_id` | `customer_id` | Join đơn-khách |
| `ix_orders_purchase_ts` | `order_purchase_timestamp` | Lọc thời gian |
| `ix_orders_status_purchase_ts` | `(order_status, order_purchase_timestamp)` | Lọc trạng thái và thời gian |
| `ix_orders_region_id`, `ix_orders_province_id`, `ix_orders_channel_id` | các FK tương ứng | Lọc/join theo miền, tỉnh, kênh |
| `ix_order_items_product_id`, `ix_order_items_seller_id` | các FK tương ứng | Join dòng hàng |
| `ix_payments_order_id`, `ix_reviews_order_id` | `order_id` | Join chi tiết đơn |
| `ix_order_promotions_promotion_id` | `promotion_id` | Tra cứu đơn theo khuyến mãi |
| `ix_employees_province_id` | `province_id` | Lọc nhân sự theo tỉnh |
| `ix_business_events_date_region` | `(event_date, region_id)` | Lọc sự kiện theo ngày/miền |
| `ix_business_events_channel_id` | `channel_id` | Lọc theo kênh |

## Thứ tự tạo

`regions`, `channels`, `categories`, `promotions` → `provinces`, `customers`, `sellers`, `products`, `employees` → `orders`, `business_events` → `order_items`, `payments`, `reviews`, `order_promotions`.

## Cần xác nhận trước khi nạp CSV

Đối chiếu 91 cột và giá trị thực tế với CSV, đặc biệt tên cột danh mục tiếng Anh, các trạng thái `order_status`, tính nullable của dữ liệu nguồn và việc `category_id` có được ánh xạ cho mọi sản phẩm hay không. Không xóa bảng/dữ liệu để chạy lại script.
