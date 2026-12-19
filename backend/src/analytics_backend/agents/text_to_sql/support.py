"""App help uses reviewed text, never invented capabilities or business facts."""
from analytics_backend.schemas.uc01 import AssistantMessage

REPLIES = {
    'greeting': 'Xin chào! Tôi là Trợ lý Việt Kết. Bạn có thể hỏi về dữ liệu kinh doanh, khả năng của tôi hoặc cách dùng ứng dụng.',
    'capabilities': 'Tôi hỗ trợ hỏi đáp dữ liệu kinh doanh bằng tiếng Việt: tổng hợp, so sánh và xem dữ liệu theo phạm vi tài khoản. Bạn có thể xem SQL và bảng kết quả khi có truy vấn. Ví dụ: “Đếm số đơn hàng trong tháng 9/2026”. Tôi cũng hỗ trợ chào hỏi và hướng dẫn dùng app. Khi thiếu dữ liệu hoặc thông tin, tôi sẽ thông báo hoặc hỏi lại.',
    'app_help': 'Nhập câu hỏi vào ô chat rồi nhấn Enter hoặc Gửi; Shift + Enter để xuống dòng. Với câu hỏi dữ liệu, hãy nêu chỉ số, thời gian và phạm vi cần xem. Khi có truy vấn, bấm SQL để xem câu lệnh và xem bảng kết quả bên dưới. Dùng Lịch sử để mở hội thoại cũ, thanh mốc bên phải để tới một câu hỏi, hoặc Hỏi đáp mới để bắt đầu. Bạn có thể bấm Dừng khi lượt đang xử lý và trả lời trực tiếp khi hệ thống yêu cầu làm rõ.',
    'out_of_scope': 'Tôi hỗ trợ hỏi đáp dữ liệu kinh doanh, chào hỏi, giới thiệu khả năng và hướng dẫn dùng ứng dụng. Bạn có thể hỏi “Bạn có thể làm gì?” hoặc gửi một câu hỏi về dữ liệu.',
}


EXAMPLES = '''Bạn có thể thử các câu sau:
1. Đếm đơn hàng: “Có bao nhiêu đơn hàng trong dữ liệu?”
2. Tổng hợp: “GMV năm 2025 theo từng tháng là bao nhiêu?”
3. So sánh: “So sánh số đơn hàng theo kênh bán trong năm 2025.”
4. Hướng dẫn: “Làm sao xem SQL của câu trả lời?”

Đây là các câu hỏi mẫu, chưa phải kết quả truy vấn. Gửi một câu cụ thể để tôi chạy trên dữ liệu trong phạm vi tài khoản của bạn. Nếu không nêu thời gian khi đếm đơn, tôi sẽ đếm toàn bộ thời gian trong phạm vi được cấp.'''


def support_answer(kind, examples=False):
    text = EXAMPLES if kind == 'capabilities' and examples else REPLIES[kind]
    return AssistantMessage(kind=kind, answer_text=text)
