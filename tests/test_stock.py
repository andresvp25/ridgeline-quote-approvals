import logging
from urllib.error import HTTPError

from app import stock


def test_retries_exhausted_returns_none(monkeypatch, caplog):
    calls = []

    def always_503(url, timeout):
        calls.append(timeout)
        raise HTTPError(url, 503, "unavailable", {}, None)

    monkeypatch.setattr(stock, "urlopen", always_503)
    waits = []
    with caplog.at_level(logging.WARNING):
        assert stock.fetch_stock(["P1"], "http://x", sleep=waits.append) is None
    assert len(calls) == 4 and set(calls) == {2}
    assert waits == [0.5, 1, 2]
    assert sum("retrying" in r.message for r in caplog.records) == 3
