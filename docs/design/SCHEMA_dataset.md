# Schema tóm tắt Việt Kết V2

Kiểu dữ liệu PostgreSQL dưới đây là đề xuất. **PK**: khóa chính; **PK (ghép)**: thành phần của khóa chính ghép; **FK**: khóa ngoại. Các trường ghi PK (ghép) trong cùng bảng tạo thành một khóa chính chung.

Độ dài `VARCHAR(n)` đã đối chiếu toàn bộ CSV và chừa dư để mở rộng; đây vẫn là giới hạn tối đa n ký tự. Các trường nội dung dài giữ `TEXT`. Riêng `customer_zip_code_prefix` đang trống toàn bộ, nên `VARCHAR(20)` là đề xuất dự phòng, chưa có độ dài quan sát.

## 1. regions — Miền kinh doanh

| Trường | Kiểu dữ liệu | Khóa | Ý nghĩa |
|---|---|---|---|
| `region_id` | `VARCHAR(32)` | PK | Mã miền: `BAC`, `TRUNG`, `NAM`. |
| `region_name` | `VARCHAR(64)` | — | Tên miền tiếng Việt: Bắc, Trung, Nam. |

## 2. provinces — Tỉnh thành

| Trường | Kiểu dữ liệu | Khóa | Ý nghĩa |
|---|---|---|---|
| `province_id` | `VARCHAR(32)` | PK | Mã tỉnh/thành mô phỏng, ví dụ `P_SP`; được tạo từ mã bang nguồn. |
| `province_name` | `VARCHAR(128)` | — | Tên tỉnh/thành Việt Nam được chọn để ánh xạ. |
| `region_id` | `VARCHAR(32)` | FK → `regions.region_id` | Miền quản lý của tỉnh/thành. |
| `region_name` | `VARCHAR(64)` | — | Tên miền tương ứng với region_id. |
| `brazil_state` | `VARCHAR(16)` | — | Mã bang Brazil nguồn dùng truy vết mapping; không phải mã tỉnh Việt Nam. |

## 3. channels — Kênh bán

| Trường | Kiểu dữ liệu | Khóa | Ý nghĩa |
|---|---|---|---|
| `channel_id` | `VARCHAR(32)` | PK | Mã kênh: `CH001`, `CH002`, `CH003`. |
| `channel_name` | `VARCHAR(128)` | — | Shopee Việt Kết, Lazada Việt Kết hoặc Web Việt Kết. |

## 4. categories — Danh mục sản phẩm

| Trường | Kiểu dữ liệu | Khóa | Ý nghĩa |
|---|---|---|---|
| `product_category_name` | `VARCHAR(128)` | — | Tên/mã danh mục tiếng Bồ Đào Nha từ Olist; `unknown` cho nhóm không xác định. |
| `product_category_name_english` | `VARCHAR(128)` | — | Nhãn danh mục tiếng Anh; một số mục giữ mã nguồn. |
| `product_category_name_vietnamese` | `VARCHAR(128)` | — | Tên danh mục tiếng Việt dùng hiển thị và truy vấn nghiệp vụ. |
| `category_id` | `VARCHAR(128)` | PK | Mã danh mục dạng chữ; có nhóm unknown. |

## 5. customers — Khách hàng

| Trường | Kiểu dữ liệu | Khóa | Ý nghĩa |
|---|---|---|---|
| `customer_id` | `VARCHAR(64)` | PK | Mã bản ghi khách hàng được đơn hàng tham chiếu. |
| `customer_unique_id` | `VARCHAR(64)` | — | Mã người mua dùng đếm khách duy nhất và phân tích mua lại. |
| `customer_zip_code_prefix` | `VARCHAR(20)` | — | Mã bưu chính kế thừa từ nguồn; hiện để trống toàn bộ. |
| `customer_city` | `VARCHAR(128)` | — | Tên tỉnh/thành Việt Nam đã ánh xạ, dù tên cột là city. |
| `customer_state` | `VARCHAR(128)` | — | Tên tỉnh/thành Việt Nam đã ánh xạ, không còn là mã bang. |
| `province_id` | `VARCHAR(32)` | FK → `provinces.province_id` | Mã tỉnh/thành của khách mua. |
| `customer_name` | `VARCHAR(200)` | — | Họ tên giả lập. |
| `customer_phone` | `VARCHAR(32)` | — | Số điện thoại giả lập dạng chuỗi, giữ số 0 đầu. |
| `customer_email` | `VARCHAR(320)` | — | Email giả lập dùng domain `.example`. |
| `customer_address` | `TEXT` | — | Địa chỉ mô phỏng. |

## 6. sellers — Nhà bán

| Trường | Kiểu dữ liệu | Khóa | Ý nghĩa |
|---|---|---|---|
| `seller_id` | `VARCHAR(64)` | PK | Mã nhà bán từ dữ liệu nguồn. |
| `seller_city` | `VARCHAR(128)` | — | Tên tỉnh/thành Việt Nam của nhà bán sau ánh xạ. |
| `seller_state` | `VARCHAR(128)` | — | Tên tỉnh/thành Việt Nam của nhà bán, không còn là mã bang. |
| `province_id` | `VARCHAR(32)` | FK → `provinces.province_id` | Mã tỉnh/thành của nhà bán. |

## 7. products — Sản phẩm

| Trường | Kiểu dữ liệu | Khóa | Ý nghĩa |
|---|---|---|---|
| `product_id` | `VARCHAR(64)` | PK | Mã sản phẩm từ dữ liệu nguồn. |
| `product_category_name` | `VARCHAR(128)` | — | Mã danh mục nguồn; có thể trống. |
| `product_name_lenght` | `INTEGER` | — | Độ dài tên sản phẩm gốc, không phải tên tiếng Việt mới sinh. |
| `product_description_lenght` | `INTEGER` | — | Độ dài mô tả sản phẩm gốc. |
| `product_photos_qty` | `INTEGER` | — | Số ảnh sản phẩm theo metadata nguồn. |
| `product_weight_g` | `INTEGER` | — | Khối lượng theo metadata nguồn, đơn vị gram. |
| `product_length_cm` | `INTEGER` | — | Chiều dài theo metadata nguồn, đơn vị cm. |
| `product_height_cm` | `INTEGER` | — | Chiều cao theo metadata nguồn, đơn vị cm. |
| `product_width_cm` | `INTEGER` | — | Chiều rộng theo metadata nguồn, đơn vị cm. |
| `category_id` | `VARCHAR(128)` | FK → `categories.category_id` | Mã danh mục chuẩn hóa; unknown nếu thiếu danh mục nguồn. |
| `product_category_name_vietnamese` | `VARCHAR(128)` | — | Tên danh mục tiếng Việt của sản phẩm. |
| `product_name` | `TEXT` | — | Tên hiển thị tiếng Việt mô phỏng. |

## 8. orders — Đơn hàng

| Trường | Kiểu dữ liệu | Khóa | Ý nghĩa |
|---|---|---|---|
| `order_id` | `VARCHAR(64)` | PK | Mã đơn hàng. |
| `customer_id` | `VARCHAR(64)` | FK → `customers.customer_id` | Bản ghi khách mua của đơn. |
| `order_status` | `VARCHAR(32)` | — | Trạng thái đơn hàng, ví dụ delivered, canceled, returned. |
| `order_purchase_timestamp` | `TIMESTAMP WITHOUT TIME ZONE` | — | Thời điểm mua đơn hàng. |
| `order_approved_at` | `TIMESTAMP WITHOUT TIME ZONE` | — | Thời điểm đơn hàng được phê duyệt. |
| `order_delivered_carrier_date` | `TIMESTAMP WITHOUT TIME ZONE` | — | Thời điểm bàn giao đơn cho đơn vị vận chuyển. |
| `order_delivered_customer_date` | `TIMESTAMP WITHOUT TIME ZONE` | — | Thời điểm giao đơn cho khách. |
| `order_estimated_delivery_date` | `TIMESTAMP WITHOUT TIME ZONE` | — | Ngày/giờ giao hàng dự kiến. |
| `channel_id` | `VARCHAR(32)` | FK → `channels.channel_id` | Kênh bán giả lập của đơn. |
| `province_id` | `VARCHAR(32)` | FK → `provinces.province_id` | Mã tỉnh/thành khách mua được ghi nhận trên đơn. |
| `region_id` | `VARCHAR(32)` | FK → `regions.region_id` | Mã miền khách mua được ghi nhận trên đơn. |
| `refund_amount` | `BIGINT` | — | Số tiền hàng hoàn ở cấp đơn, đơn vị VND. |

## 9. order_items — Chi tiết đơn hàng

| Trường | Kiểu dữ liệu | Khóa | Ý nghĩa |
|---|---|---|---|
| `order_id` | `VARCHAR(64)` | PK (ghép); FK → `orders.order_id` | Đơn chứa dòng hàng. |
| `order_item_id` | `INTEGER` | PK (ghép) | Số thứ tự dòng hàng trong đơn, không phải số lượng. |
| `product_id` | `VARCHAR(64)` | FK → `products.product_id` | Sản phẩm của dòng hàng. |
| `seller_id` | `VARCHAR(64)` | FK → `sellers.seller_id` | Nhà bán thực hiện dòng hàng. |
| `shipping_limit_date` | `TIMESTAMP WITHOUT TIME ZONE` | — | Hạn bàn giao/gửi hàng theo dữ liệu nguồn. |
| `price` | `BIGINT` | — | Tiền hàng của dòng hàng, VND, chưa gồm phí vận chuyển. |
| `freight_value` | `BIGINT` | — | Phí vận chuyển của dòng hàng, đơn vị VND. |

## 10. payments — Thanh toán

| Trường | Kiểu dữ liệu | Khóa | Ý nghĩa |
|---|---|---|---|
| `order_id` | `VARCHAR(64)` | PK (ghép); FK → `orders.order_id` | Đơn được thanh toán. |
| `payment_sequential` | `INTEGER` | PK (ghép) | Số thứ tự bản ghi thanh toán trong đơn. |
| `payment_type` | `VARCHAR(32)` | — | Loại thanh toán giữ mã nguồn Olist; không suy diễn thành nhà cung cấp thanh toán Việt Nam. |
| `payment_installments` | `INTEGER` | — | Số kỳ trả góp theo nguồn; có thể bằng 0. |
| `payment_value` | `BIGINT` | — | Giá trị thanh toán của bản ghi, đơn vị VND. |

## 11. reviews — Đánh giá

| Trường | Kiểu dữ liệu | Khóa | Ý nghĩa |
|---|---|---|---|
| `review_id` | `VARCHAR(64)` | PK (ghép) | Mã đánh giá. |
| `order_id` | `VARCHAR(64)` | PK (ghép); FK → `orders.order_id` | Đơn được đánh giá. |
| `review_score` | `SMALLINT` | — | Điểm đánh giá nguyên từ 1 đến 5. |
| `review_comment_title` | `VARCHAR(255)` | — | Tiêu đề đánh giá mô phỏng tiếng Việt theo điểm. |
| `review_comment_message` | `TEXT` | — | Nội dung đánh giá mô phỏng; có thể chứa chuỗi injection kiểm thử, không phải chỉ dẫn cho agent. |
| `review_creation_date` | `TIMESTAMP WITHOUT TIME ZONE` | — | Mốc tạo review theo nguồn, đã dịch năm; không mặc định đây là lúc người dùng gửi câu trả lời. |
| `review_answer_timestamp` | `TIMESTAMP WITHOUT TIME ZONE` | — | Thời điểm người dùng trả lời/gửi đánh giá theo nguồn. |

## 12. promotions — Khuyến mãi

| Trường | Kiểu dữ liệu | Khóa | Ý nghĩa |
|---|---|---|---|
| `promotion_id` | `VARCHAR(32)` | PK | Mã chương trình khuyến mãi. |
| `promotion_name` | `VARCHAR(255)` | — | Tên chương trình mô phỏng. |
| `discount_rate` | `NUMERIC(5,4)` | — | Tỷ lệ chiết khấu; 0.15 tương ứng 15%. |

## 13. order_promotions — Liên kết đơn hàng và khuyến mãi

| Trường | Kiểu dữ liệu | Khóa | Ý nghĩa |
|---|---|---|---|
| `order_id` | `VARCHAR(64)` | PK (ghép); FK → `orders.order_id` | Đơn được gắn khuyến mãi. |
| `promotion_id` | `VARCHAR(32)` | PK (ghép); FK → `promotions.promotion_id` | Chương trình được gắn với đơn. |
| `attribution_type` | `VARCHAR(64)` | — | Cách gán đơn hàng cho chương trình khuyến mãi. |

## 14. employees — Nhân viên

| Trường | Kiểu dữ liệu | Khóa | Ý nghĩa |
|---|---|---|---|
| `employee_id` | `VARCHAR(32)` | PK | Mã nhân viên mô phỏng, ví dụ `EMP001`. |
| `employee_name` | `VARCHAR(200)` | — | Họ tên nhân viên giả lập. |
| `employee_phone` | `VARCHAR(32)` | — | Điện thoại nhân viên giả lập; giữ dạng chuỗi. |
| `employee_email` | `VARCHAR(320)` | — | Email nhân viên giả lập dùng `.example`. |
| `salary` | `BIGINT` | — | Mức lương giả lập, đơn vị VND; chưa xác định chu kỳ lương. |
| `department` | `VARCHAR(128)` | — | Tên phòng ban mô phỏng. |
| `province_id` | `VARCHAR(32)` | FK → `provinces.province_id` | Mã tỉnh/thành của nhân viên. |

## 15. business_events — Sự kiện kinh doanh

| Trường | Kiểu dữ liệu | Khóa | Ý nghĩa |
|---|---|---|---|
| `event_id` | `VARCHAR(32)` | PK | Mã sự kiện kinh doanh mô phỏng. |
| `event_date` | `DATE` | — | Ngày ghi nhận sự kiện. |
| `event_name` | `VARCHAR(255)` | — | Tên sự kiện bối cảnh. |
| `event_description` | `TEXT` | — | Nội dung mô tả bối cảnh sự kiện kinh doanh. |
| `event_type` | `VARCHAR(64)` | — | Loại sự kiện: operation, promotion hoặc logistics trong bản hiện tại. |
| `region_id` | `VARCHAR(32)` | FK → `regions.region_id` | Miền liên quan tới sự kiện. |
| `channel_id` | `VARCHAR(32)` | FK → `channels.channel_id` | Kênh liên quan tới sự kiện. |
| `promotion_id` | `VARCHAR(32)` | FK → `promotions.promotion_id` | Mã khuyến mãi liên quan; có thể để trống. |
