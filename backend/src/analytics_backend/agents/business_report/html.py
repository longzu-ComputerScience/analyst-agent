import re
from base64 import b64encode
from datetime import date, timedelta
from hashlib import sha256
from html import escape
from pathlib import Path

SCOPE_LABEL = {'all': 'Toàn quốc', 'north': 'Miền Bắc', 'central': 'Miền Trung', 'south': 'Miền Nam'}
REGION_LABEL = {'BAC': SCOPE_LABEL['north'], 'TRUNG': SCOPE_LABEL['central'], 'NAM': SCOPE_LABEL['south']}
VI_NUMBER_SEPARATORS = str.maketrans(',.', '.,')
ISO_DATE_IN_TEXT = re.compile(r'\b\d{4}-\d{2}-\d{2}\b')
REPORT_CSS = Path(__file__).with_name('report.css').read_text(encoding='utf-8')
REPORT_STYLE_HASH = b64encode(sha256(REPORT_CSS.encode('utf-8')).digest()).decode('ascii')


def calendar_label(value, *, month_only=False):
    try:
        day = date.fromisoformat(value) if isinstance(value, str) else value
    except ValueError:
        return value
    month = f'{day.month:02d}/{day.year:04d}'
    return month if month_only else f'{day.day:02d}/{month}'


def chart_comment(kind, points, unit):
    if kind == 'line':
        first, last = points[0], points[-1]
        highest = max(points, key=lambda point: point[1])
        return (f'Chỉ số đạt {number(first[1])} {unit} tại {first[0]} và '
                f'{number(last[1])} {unit} tại {last[0]}. '
                f'Mức cao nhất là {number(highest[1])} {unit} tại {highest[0]}.')

    current_label, current_value = points[0]
    comparisons = []
    for label, value in points[1:]:
        difference = abs(current_value - value)
        if not difference:
            comparisons.append(f'bằng {label.lower()}')
            continue
        direction = 'cao hơn' if current_value > value else 'thấp hơn'
        gap_unit = 'điểm phần trăm' if unit == '%' else unit
        comparisons.append(f'{direction} {label.lower()} {number(difference)} {gap_unit}')
    return f'{current_label} đạt {number(current_value)} {unit}, ' + ' và '.join(comparisons) + '.'


def chart_svg(chart):
    width, height = 680, 255
    left, right, top, bottom = 103, 650, 28, 197
    points = [(str(x), y) for trace in chart.data for x, y in zip(trace['x'], trace['y'])]
    labels = list(dict.fromkeys(x for x, _ in points))
    display_labels = {label: calendar_label(label, month_only=chart.fields.get('x') == 'month')
                      if chart.type == 'line' else label for label in labels}
    observed = [(label, value) for label, value in points if value is not None]
    numbers = [value for _, value in observed]
    low, high = min(0, min(numbers)), max(0, max(numbers))
    high = high if high > low else low + 1
    positions = ([date.fromisoformat(label).toordinal() for label in labels]
                 if chart.type == 'line' else list(range(len(labels))))
    step = (right - left) / (positions[-1] - positions[0] + 1)
    x_positions = {label: left + (position - positions[0] + 0.5) * step
                   for label, position in zip(labels, positions)}

    def x_at(label):
        return x_positions[str(label)]

    def y_at(value):
        return bottom - (value - low) / (high - low) * (bottom - top)

    title = escape(chart.fields['title'])
    unit = chart.fields['unit']
    markup = [f'<figure><figcaption>{title} ({escape(unit)})</figcaption>',
              f'<svg viewBox="0 0 {width} {height}" role="img" aria-label="{title}">']
    for i in range(5):
        value = low + (high - low) * i / 4
        y = y_at(value)
        markup.append(f'<line x1="{left}" y1="{y:.2f}" x2="{right}" y2="{y:.2f}" stroke="#cbd5e1"/>'
                      f'<text x="{left - 6}" y="{y + 4:.2f}" text-anchor="end" font-size="12">{number(value)}</text>')
    for i, label in enumerate(labels):
        if i % max(1, (len(labels) + 4) // 5) == 0 or i == len(labels) - 1:
            markup.append(f'<text x="{x_at(label):.2f}" y="219" text-anchor="middle" font-size="11">'
                          f'{escape(display_labels[label])}</text>')
    for trace in chart.data:
        coords = [(x_at(x), y_at(y)) for x, y in zip(trace['x'], trace['y']) if y is not None]
        if chart.type == 'bar':
            baseline = y_at(0)
            for x, y in coords:
                markup.append(f'<rect x="{x-step/4:.2f}" y="{min(y, baseline):.2f}" width="{step/2:.2f}" '
                              f'height="{abs(baseline-y):.2f}" fill="#2563eb"/>')
        else:
            path = ' '.join(f'{x:.2f},{y:.2f}' for x, y in coords)
            markup.append(f'<polyline points="{path}" fill="none" stroke="#2563eb" stroke-width="2"/>')
            for x, y in coords:
                markup.append(f'<circle cx="{x:.2f}" cy="{y:.2f}" r="3" fill="#2563eb"/>')
    comment = chart_comment(chart.type, [(display_labels[x], y) for x, y in observed], unit)
    markup.append(f'</svg><p class="chart-comment">{escape(comment)}</p>'
                  '<details><summary>Dữ liệu biểu đồ</summary><table><tbody>')
    markup.extend(f'<tr><th scope="row">{escape(display_labels[x])}</th><td>{number(y)}</td></tr>'
                  for x, y in points)
    markup.append('</tbody></table></details></figure>')
    return ''.join(markup)


def number(value):
    return '—' if value is None else f'{value:,.2f}'.translate(VI_NUMBER_SEPARATORS)


def render_html(report):
    title = escape(report.title)
    kpis = ''.join(f'<tr><th scope="row">{escape(k.label)}<small>{escape(k.unit)}</small></th><td>{number(k.value)}</td>'
                   f'<td>{number(k.prev)}</td><td>{number(k.yoy)}</td><td>{number(k.delta_pct)}</td></tr>'
                   for k in report.kpis)
    highlights = ''.join(f'<li>{escape(h.text)}'
                         f'{" [" + escape(", ".join(h.event_refs)) + "]" if h.event_refs else ""}</li>'
                         for h in report.highlights)
    events = ''.join(f'<li><strong>{escape(e.event_name)}</strong><small>{escape(e.event_id)} · '
                     f'{escape(calendar_label(e.event_date))} · {REGION_LABEL.get(e.region_id, SCOPE_LABEL["all"])}</small>'
                     f'<p>{escape(e.event_description)}</p></li>' for e in report.events)
    notes = ''.join(f'<li>{escape(ISO_DATE_IN_TEXT.sub(lambda match: calendar_label(match[0]), note))}</li>'
                    for note in report.caveats)
    charts = ''.join(chart_svg(chart) for chart in report.charts)
    windows = ''.join(f'<div><dt>{label}</dt><dd>{escape(calendar_label(window.start_date))} – '
                      f'{calendar_label(date.fromisoformat(window.query_end_date) - timedelta(days=1))}</dd></div>'
                      for key, label in [('current', 'Kỳ này'), ('prev', 'Kỳ trước'), ('yoy', 'Cùng kỳ năm trước')]
                      if (window := report.windows.get(key)) and window.query_end_date)
    events_section = f'<section class="panel"><h2>Nhật ký sự kiện</h2><ul class="events">{events}</ul></section>' if events else ''
    notes_section = f'<section class="panel notes"><h2>Lưu ý về dữ liệu</h2><ul class="points">{notes}</ul></section>' if notes else ''
    return (
        '<!doctype html><html lang="vi"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f'<title>{title}</title><style>{REPORT_CSS}</style></head><body><main>'
        f'<header class="hero"><h1>{title}</h1><p class="meta"><span>{SCOPE_LABEL[report.scope]}</span>'
        f'<span>{escape(calendar_label(report.period_start))} – {escape(calendar_label(report.period_end))}</span>'
        f'<span>Chốt dữ liệu {escape(calendar_label(report.data_cutoff))}</span></p>'
        f'<div class="overview"><h2>Tóm tắt điều hành</h2><p>{escape(report.summary)}</p></div></header>'
        f'<section class="panel"><h2>Chỉ số kinh doanh</h2><dl class="periods">{windows}</dl>'
        '<div class="table-scroll" tabindex="0" role="region" aria-label="Bảng so sánh chỉ số">'
        '<table class="kpis"><thead><tr><th scope="col">KPI</th><th scope="col">Kỳ này</th>'
        '<th scope="col">Kỳ trước</th><th scope="col">Cùng kỳ năm trước</th>'
        f'<th scope="col">So với kỳ trước (%)</th></tr></thead><tbody>{kpis}</tbody></table></div></section>'
        f'<div class="charts">{charts}</div>'
        f'<section class="panel"><h2>Điểm đáng chú ý</h2><ul class="points">{highlights}</ul></section>'
        f'{events_section}{notes_section}</main></body></html>'
    )

