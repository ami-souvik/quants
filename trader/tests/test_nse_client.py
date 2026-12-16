"""
Unit tests for `trader.nse.NSEClient` and verification that `nselib` is
completely removed from production code.
"""
from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

import httpx
import pytest

from trader.nse import NSEClient, get_nse_client


def _make_response(status_code: int, json_data=None) -> MagicMock:
    resp = MagicMock(spec=httpx.Response)
    resp.status_code = status_code
    resp.json.return_value = json_data
    if status_code >= 400:
        req = httpx.Request("GET", "https://www.nseindia.com/api/test")
        resp.raise_for_status.side_effect = httpx.HTTPStatusError(
            f"HTTP {status_code}", request=req, response=resp
        )
    else:
        resp.raise_for_status.return_value = None
    return resp


class TestNSEClientRetriesAndCookies:
    def test_warmup_runs_once_before_get(self):
        mock_http = MagicMock(spec=httpx.Client)
        mock_http.cookies = {"nsit": "abc"}
        mock_http.get.side_effect = [
            _make_response(200),  # warmup
            _make_response(200, [{"category": "DII"}]),  # api call
        ]

        client = NSEClient(timeout_seconds=5.0, max_retries=2, backoff_base=0.0)
        data = client.get_json("/api/fiidiiTradeReact", client=mock_http)

        assert data == [{"category": "DII"}]
        assert mock_http.get.call_args_list[0].args[0] == "https://www.nseindia.com/market-data/live-equity-market"
        assert mock_http.get.call_args_list[1].args[0] == "https://www.nseindia.com/api/fiidiiTradeReact"
        assert client._warmed_up is True

    def test_403_triggers_cookie_refresh_and_retry(self):
        mock_http = MagicMock(spec=httpx.Client)
        mock_http.get.side_effect = [
            _make_response(200),  # initial warmup
            _make_response(403),  # first API attempt -> 403
            _make_response(200),  # cookie refresh warmup
            _make_response(200, {"ok": True}),  # second API attempt -> 200
        ]

        client = NSEClient(timeout_seconds=5.0, max_retries=3, backoff_base=0.0)
        with patch("trader.nse.client.time.sleep"):
            data = client.get_json("/api/test", client=mock_http)

        assert data == {"ok": True}
        assert mock_http.get.call_count == 4

    def test_retries_transient_timeout_then_succeeds(self):
        mock_http = MagicMock(spec=httpx.Client)
        mock_http.get.side_effect = [
            _make_response(200),  # initial warmup
            httpx.ReadTimeout("timed out"),  # attempt 1
            _make_response(200, [{"symbol": "RELIANCE"}]),  # attempt 2
        ]

        client = NSEClient(timeout_seconds=5.0, max_retries=3, backoff_base=0.0)
        with patch("trader.nse.client.time.sleep"):
            data = client.get_json("/api/test", client=mock_http)

        assert data == [{"symbol": "RELIANCE"}]

    def test_raises_after_exhausting_retries(self):
        mock_http = MagicMock(spec=httpx.Client)
        mock_http.get.side_effect = [
            _make_response(200),  # warmup
            httpx.ConnectTimeout("connect failed"),
            httpx.ConnectTimeout("connect failed"),
        ]

        client = NSEClient(timeout_seconds=5.0, max_retries=2, backoff_base=0.0)
        with patch("trader.nse.client.time.sleep"):
            with pytest.raises(httpx.ConnectTimeout):
                client.get_json("/api/test", client=mock_http)


class TestNSEClientDomainHelpers:
    def test_fetch_fii_dii(self):
        client = get_nse_client()
        sample = [{"category": "FII/FPI", "netValue": "100.0"}]
        with patch.object(client, "get_json", return_value=sample) as mock_get:
            assert client.fetch_fii_dii() == sample
        mock_get.assert_called_once_with("/api/fiidiiTradeReact")

    def test_fetch_corporate_actions(self):
        client = get_nse_client()
        sample = [{"symbol": "INFY", "subject": "Dividend"}]
        with patch.object(client, "get_json", return_value=sample) as mock_get:
            assert client.fetch_corporate_actions("01-12-2026", "15-12-2026") == sample
        mock_get.assert_called_once_with(
            "/api/corporates-corporateActions",
            params={"index": "equities", "from_date": "01-12-2026", "to_date": "15-12-2026"},
        )

    def test_fetch_asm_and_gsm_symbols(self):
        client = get_nse_client()
        asm_payload = {
            "longterm": {"data": [{"symbol": " aaatech "}]},
            "shortterm": {"data": [{"symbol": "ATMASTCO"}]},
        }
        with patch.object(client, "get_json", return_value=asm_payload) as mock_asm:
            assert client.fetch_asm_symbols() == {"AAATECH", "ATMASTCO"}
        mock_asm.assert_called_once_with("/api/reportASM")

        gsm_payload = [{"symbol": " agstra "}, {"symbol": "XYZ"}]
        with patch.object(client, "get_json", return_value=gsm_payload) as mock_gsm:
            assert client.fetch_gsm_symbols() == {"AGSTRA", "XYZ"}
        mock_gsm.assert_called_once_with("/api/reportGSM")

    def test_fetch_trading_holidays(self):
        client = get_nse_client()
        with patch.object(client, "get_json", return_value={"CM": [{"tradingDate": "25-Dec-2026"}]}):
            assert client.fetch_trading_holidays() == [{"tradingDate": "25-Dec-2026"}]


def test_nselib_completely_removed_from_trader_source():
    """Guardrail: no production module under trader/ imports nselib."""
    import ast

    trader_root = Path(__file__).resolve().parents[1]
    offenders: list[str] = []
    for py_file in trader_root.rglob("*.py"):
        if "tests" in py_file.parts or "__pycache__" in py_file.parts:
            continue
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                if any(alias.name == "nselib" or alias.name.startswith("nselib.") for alias in node.names):
                    offenders.append(str(py_file.relative_to(trader_root)))
            elif isinstance(node, ast.ImportFrom):
                if node.module and (node.module == "nselib" or node.module.startswith("nselib.")):
                    offenders.append(str(py_file.relative_to(trader_root)))
    assert offenders == [], f"Unexpected nselib imports in production code: {offenders}"
