import pytest

from analytics_db_tools.schema_tool import BUSINESS_TABLES


def test_business_tables_count():
    # Design §6 records 15 tables; the adapter cost of 16 round-trips depends on it.
    assert len(BUSINESS_TABLES) == 15
