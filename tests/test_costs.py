import pytest

from tracker.costs import convert


def test_costs():
    row = dict(project_id="x", amount=dict(currency="usd", value="0.012345678"))
    bucket = dict(start_time=1704067200, end_time=1704153600, results=[row, row])
    assert convert(bucket)[0].usd_nanos == 24691356
    with pytest.raises(ValueError):
        convert(dict(bucket, start_time=1))
    row["amount"]["currency"] = "eur"
    with pytest.raises(ValueError):
        convert(bucket)
