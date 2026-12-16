"""
Tests for trader/wallet (PaperWallet, BrokerWallet) and trader/mock (MockRuntime).
"""
from __future__ import annotations

import pytest

from trader.config.settings import Settings
from trader.mock import MockRuntime, MockTickerGraph
from trader.orchestration.runtime import LiveRuntime, get_runtime
from trader.wallet import BrokerWallet, InsufficientFundsError, PaperWallet


class TestPaperWallet:
    def test_debit_credit_and_balance_checks(self):
        recorded = []
        w = PaperWallet(100_000.0, on_transaction=recorded.append)
        assert w.balance() == 100_000.0
        assert w.can_afford(50_000.0) is True
        assert w.can_afford(150_000.0) is False

        tx1 = w.debit(40_000.0, reference="BUY:TCS", metadata={"qty": 10})
        assert tx1.side == "DEBIT"
        assert w.balance() == 60_000.0
        assert tx1.balance_after_inr == 60_000.0

        tx2 = w.credit(15_000.0, reference="SELL:TCS", metadata={"qty": 4})
        assert tx2.side == "CREDIT"
        assert w.balance() == 75_000.0
        assert len(w.transactions()) == 2
        assert len(recorded) == 2

    def test_overdraft_raises_insufficient_funds(self):
        w = PaperWallet(1_000.0)
        with pytest.raises(InsufficientFundsError):
            w.debit(5_000.0, reference="BUY:RELIANCE")
        assert w.balance() == 1_000.0

    def test_broker_wallet_is_disabled_in_paper_mode(self):
        bw = BrokerWallet()
        with pytest.raises(NotImplementedError):
            bw.balance()
        with pytest.raises(NotImplementedError):
            bw.debit(100.0, reference="TEST")


class TestRuntimeWrapper:
    def test_get_runtime_selects_mock_or_live_at_root(self):
        assert isinstance(get_runtime(Settings(is_mock=True)), MockRuntime)
        assert isinstance(get_runtime(Settings(is_mock=False)), LiveRuntime)

    def test_mock_runtime_bypasses_holidays_and_uses_mock_graph(self):
        rt = MockRuntime()
        assert rt.is_holiday("2026-12-12") is False
        assert rt.check_restriction("TCS", "2026-12-12") == "CLEAR"
        assert rt.macro_extras() == {"is_mock": True}
        assert isinstance(rt.build_graph(None, [0.0], "2026-12-12"), MockTickerGraph)
