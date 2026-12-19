import json
import logging
import pytest
from analytics_db_tools.output_safety import scan_output, safe_trace


def test_uuid_is_not_a_phone():
    scan_output({'request_id': '3a084987-9804-4869-966b-ca1bb299ec7e'})


def test_contact_block_and_trace_sink(caplog):
    with pytest.raises(ValueError):
        scan_output({'email': 'canary@example.test'})
    with pytest.raises(ValueError):
        scan_output({'value': '0901234567'})
    with caplog.at_level(logging.INFO, logger='analytics.trace'):
        safe_trace(request_id='r', stage='policy_denied', sql='SELECT secret', password='secret', rows=[{'email': 'canary@example.test'}])
    assert 'secret' not in caplog.text
    assert 'canary' not in caplog.text


def test_money_not_phone():
    scan_output({'total': 142600000000, 'answer_text': 'Kết quả: 142600000000.'})


def test_mcp_fields_reach_the_sink(caplog):
    with caplog.at_level(logging.INFO, logger='analytics.trace'):
        clean = safe_trace(stage='mcp.tool_call', tool='run_query',
                           client_id='11111111-1111-1111-1111-111111111111',
                           scope='business:read,data:read', transport='stdio',
                           duration_ms=12.5, row_count=3,
                           sql_fingerprint='a' * 64)
    assert clean['tool'] == 'run_query'
    assert clean['scope'] == 'business:read,data:read'
    assert clean['transport'] == 'stdio'
    assert 'mcp.tool_call' in caplog.text


@pytest.mark.parametrize('field', ['sql', 'data', 'payload', 'result', 'rows', 'answer_text'])
def test_widening_the_allowlist_did_not_open_data_fields(field):
    # UC-09 added tool/client_id/scope/transport; data-carrying names must stay out.
    from analytics_db_tools.output_safety import SAFE_TRACE_FIELDS
    assert field not in SAFE_TRACE_FIELDS
