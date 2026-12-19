"""Build reviewed, explicit SQL references; never infer gold from agent output."""
import json
from pathlib import Path


def count(start, end, *, dimensions=None, status=None, exclude=None, region=None):
    filters = [f"o.order_purchase_timestamp >= TIMESTAMP '{start}'", f"o.order_purchase_timestamp < TIMESTAMP '{end}'"]
    if status:
        filters.append(f"o.order_status = '{status}'")
    if exclude:
        # Snapshot's reviewed dimension: CH002 = Lazada Việt Kết, not 'Lazada'.
        filters.append("c.channel_id <> 'CH002'" if exclude == 'Lazada' else f"c.channel_name <> '{exclude}'")
    if region:
        filters.append(f"o.region_id = '{region}'")
    group = {'channel': 'c.channel_name', 'region': 'r.region_name', 'status': 'o.order_status'}.get(dimensions)
    joins = ' JOIN channels c ON c.channel_id=o.channel_id' if dimensions == 'channel' or exclude else ''
    if dimensions == 'region':
        joins += ' JOIN regions r ON r.region_id=o.region_id'
    return f"SELECT {group + ', ' if group else ''}COUNT(*) AS n FROM orders o{joins} WHERE {' AND '.join(filters)}" + (f' GROUP BY {group}' if group else '')


def gmv(start, end, *, dimension=False, exclude=False):
    return ("SELECT " + ('c.channel_name, ' if dimension else '') + "SUM(i.price) AS gmv FROM orders o JOIN order_items i ON i.order_id=o.order_id" +
        (' JOIN channels c ON c.channel_id=o.channel_id' if dimension or exclude else '') +
        f" WHERE o.order_status IN ('delivered','returned') AND o.order_purchase_timestamp>=TIMESTAMP '{start}' AND o.order_purchase_timestamp<TIMESTAMP '{end}'" +
        (" AND c.channel_id<>'CH002'" if exclude else '') + (' GROUP BY c.channel_name' if dimension else ''))


def turn(question, gold, followup=True, **kwargs):
    return {'question': question, 'expected': 'sql', 'followup': followup, 'gold_sql': gold, **kwargs}


def main():
    questions = Path(__file__).parent / 'question'
    questions.mkdir(exist_ok=True)
    y25, y26 = ('2025-01-01', '2026-01-01'), ('2026-01-01', '2027-01-01')
    q2 = ('2025-04-01', '2025-07-01')
    cases = [
        {'id': 'UC04-01', 'focus': 'relative_period_dimension_exclusion_clear', 'turns': [
            turn('Đếm tổng số đơn hàng tháng 9 năm 2025.', count('2025-09-01', '2025-10-01'), False),
            turn('Còn quý trước thì sao?', count(*q2)),
            turn('Tách theo kênh bán giúp tôi.', count(*q2, dimensions='channel')),
            turn('Bỏ kênh Lazada ra.', count(*q2, dimensions='channel', exclude='Lazada')),
            turn('Xóa bộ lọc kênh, vẫn tách theo kênh.', count(*q2, dimensions='channel'))]},
        {'id': 'UC04-02', 'focus': 'new_topic_reset', 'turns': [
            turn('Đếm số đơn đã giao thành công trong năm 2025.', count(*y25, status='delivered'), False),
            turn('Đổi sang năm 2026.', count(*y26, status='delivered')),
            turn('Câu hỏi mới: đếm tổng số đơn hàng năm 2025, không lọc trạng thái.', count(*y25), False),
            turn('Tách theo miền.', count(*y25, dimensions='region')),
            turn('Bỏ phân nhóm miền, trả tổng số thôi.', count(*y25))]},
        {'id': 'UC04-03', 'focus': 'money_and_filters', 'turns': [
            turn('GMV năm 2025 là bao nhiêu?', gmv(*y25), False),
            turn('Còn năm 2026?', gmv(*y26)),
            turn('Tách theo kênh bán.', gmv(*y26, dimension=True)),
            turn('Loại Lazada ra khỏi kết quả.', gmv(*y26, dimension=True, exclude=True)),
            turn('Gộp các kênh thành tổng, vẫn giữ điều kiện loại Lazada.', gmv(*y26, exclude=True))]},
        {'id': 'UC04-04', 'focus': 'preferences_new_session_and_reopen', 'turns': [
            {'question': 'Ghi nhớ giúp tôi đơn vị hiển thị mặc định là triệu đồng.', 'expected': 'memory', 'followup': False,
             'expected_preferences': {'display_unit': 'million_vnd'}},
            turn('Đếm tổng số đơn hàng năm 2025.', count(*y25), False, new_session=True, expected_display_unit='million_vnd'),
            turn('Đổi sang năm 2026.', count(*y26), reopen=True, expected_display_unit='million_vnd'),
            turn('Tách theo trạng thái đơn.', count(*y26, dimensions='status')),
            turn('Chỉ lấy trạng thái delivered, vẫn tách theo trạng thái.', count(*y26, dimensions='status', status='delivered')),
            turn('Xóa bộ lọc trạng thái, giữ phân nhóm.', count(*y26, dimensions='status'))]},
        {'id': 'UC04-05', 'focus': 'replace_and_remove_region_filter', 'turns': [
            turn('Đếm số đơn đã giao thành công trong năm 2025.', count(*y25, status='delivered'), False),
            turn('Chỉ xem tháng 9 cùng năm.', count('2025-09-01', '2025-10-01', status='delivered')),
            turn('Còn quý trước?', count(*q2, status='delivered')),
            turn('Chỉ lấy miền Nam.', count(*q2, status='delivered', region='NAM')),
            turn('Thay miền Nam bằng miền Bắc.', count(*q2, status='delivered', region='BAC')),
            turn('Bỏ bộ lọc miền.', count(*q2, status='delivered'))]},
    ]
    (questions / 'conversations.jsonl').write_text(
        '\n'.join(json.dumps(c, ensure_ascii=False) for c in cases) + '\n', encoding='utf-8')
    short = {'id': 'UC04-COMPACT', 'focus': 'six_completed_turns_then_one_compaction', 'turns': [
        turn('Đếm đơn năm 2025.', count(*y25), False, expect_compaction=False),
        turn('Năm 2026.', count(*y26), expect_compaction=False),
        turn('Về năm 2025.', count(*y25), expect_compaction=False),
        turn('Tách theo kênh.', count(*y25, dimensions='channel'), expect_compaction=False),
        turn('Loại Lazada.', count(*y25, dimensions='channel', exclude='Lazada'), expect_compaction=False),
        turn('Xóa bộ lọc kênh.', count(*y25, dimensions='channel'), expect_compaction=False),
        turn('Gộp lại thành tổng.', count(*y25), expect_compaction=True),
        turn('Năm 2026.', count(*y26), expect_compaction=False),
    ]}
    (questions / 'compaction.jsonl').write_text(json.dumps(short, ensure_ascii=False) + '\n', encoding='utf-8')
    clarification = {'id': 'UC04-CLARIFY', 'focus': 'ambiguous_reference_same_run_resume', 'turns': [
        turn('Đếm đơn năm 2025.', count(*y25), False),
        turn('Năm 2026.', count(*y26)),
        {'question': 'So với cái kia.', 'expected': 'clarification', 'followup': True},
        turn('Ý tôi là đếm đơn năm 2025 như lần đầu, không cần so sánh.', count(*y25), reply=True),
    ]}
    (questions / 'clarification.jsonl').write_text(json.dumps(clarification, ensure_ascii=False) + '\n', encoding='utf-8')


if __name__ == '__main__':
    main()
