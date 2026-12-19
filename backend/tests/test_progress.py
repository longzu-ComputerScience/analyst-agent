import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from analytics_backend.agents.progress import fallback_session_title, progress_messages


@pytest.mark.parametrize('title,accepted', [
    ('GMV miền Nam theo tháng', True),
    ('**GMV miền Nam**', False),
    ('x' * 56, False),
    ('GMV\nmiền Nam', False),
])
def test_session_title_shares_progress_call(title, accepted):
    model = Mock()
    model.bind.return_value.invoke.return_value = SimpleNamespace(content=json.dumps({
        'session_title': title, 'generate_sql': 'Mình sẽ tính GMV theo tháng.',
    }))
    messages = progress_messages(model, 'Tính GMV theo tháng ở miền Nam.', include_title=True)
    assert messages.get('session_title') == (title if accepted else None)
    assert messages['generate_sql'] == 'Mình sẽ tính GMV theo tháng.'
    model.bind.assert_called_once_with(timeout=8)


def test_session_title_fallback_is_short_and_plain():
    title = fallback_session_title('**GMV**   theo tháng ở miền Nam trong quý III năm 2026')
    assert title.startswith('GMV theo tháng')
    assert '*' not in title and len(title) <= 55
