"""
Purpose: Placeholder wallet for future live broker funds integration.
Reads: none.
Writes: none.
Called by: future live-mode runtime (unused in paper-only v1).
Docs: docs/01-overview.md
"""
from __future__ import annotations

from typing import Any

from trader.wallet.base import Wallet, WalletTransaction


class BrokerWallet(Wallet):
    """
    Live broker wallet integration slot.
    Disabled in paper-only mode; never imports broker order APIs.
    """

    def _disabled(self) -> None:
        raise NotImplementedError(
            "BrokerWallet is disabled in paper-only mode. Set PAPER_TRADING_MODE=true and use PaperWallet."
        )

    def balance(self) -> float:
        self._disabled()
        return 0.0

    def can_afford(self, amount_inr: float) -> bool:
        self._disabled()
        return False

    def debit(
        self,
        amount_inr: float,
        reference: str,
        metadata: dict[str, Any] | None = None,
    ) -> WalletTransaction:
        self._disabled()
        raise AssertionError("unreachable")

    def credit(
        self,
        amount_inr: float,
        reference: str,
        metadata: dict[str, Any] | None = None,
    ) -> WalletTransaction:
        self._disabled()
        raise AssertionError("unreachable")

    def transactions(self) -> list[WalletTransaction]:
        self._disabled()
        return []
