"""
Purpose: Paper-trading wallet simulating real-world cash debit, credit, and balance checks.
Reads: initial cash balance.
Writes: in-memory transaction log.
Called by: trader/ledger/paper_trade.py
Docs: docs/09-modules.md
"""
from __future__ import annotations

from typing import Any, Callable

from trader.wallet.base import InsufficientFundsError, Wallet, WalletTransaction, deterministic_id


class PaperWallet(Wallet):
    """
    Simulated INR cash wallet with paise-level rounding and non-negative balance guard.
    Accepts an optional `on_transaction` hook for persistent Postgres audit logging.
    """

    def __init__(
        self,
        initial_balance_inr: float,
        on_transaction: Callable[[WalletTransaction], None] | None = None,
    ) -> None:
        if initial_balance_inr < 0:
            raise ValueError("Initial wallet balance cannot be negative.")
        self._balance_inr = round(float(initial_balance_inr), 2)
        self._transactions: list[WalletTransaction] = []
        self._on_transaction = on_transaction

    def balance(self) -> float:
        return self._balance_inr

    def set_balance(self, amount_inr: float) -> None:
        """Synchronize balance (used by tests or snapshot restoration)."""
        self._balance_inr = round(float(amount_inr), 2)

    def can_afford(self, amount_inr: float) -> bool:
        # 1 INR tolerance for floating-point rounding on fill costs
        return amount_inr <= self._balance_inr + 1.0

    def _make_tx_id(self, side: str, reference: str, metadata: dict[str, Any] | None, tx_id: str | None) -> str:
        if tx_id:
            return tx_id
        meta = metadata or {}
        trade_id = meta.get("trade_id")
        if trade_id:
            return deterministic_id("wtx", side, reference, trade_id)
        return deterministic_id("wtx", side, reference, len(self._transactions))

    def debit(
        self,
        amount_inr: float,
        reference: str,
        metadata: dict[str, Any] | None = None,
        tx_id: str | None = None,
    ) -> WalletTransaction:
        amt = round(float(amount_inr), 2)
        if amt < 0:
            raise ValueError("Debit amount must be non-negative.")
        if not self.can_afford(amt):
            raise InsufficientFundsError(
                f"Insufficient wallet balance for {reference}: need ₹{amt:,.2f}, have ₹{self._balance_inr:,.2f}"
            )
        self._balance_inr = round(max(0.0, self._balance_inr - amt), 2)
        tx = WalletTransaction(
            tx_id=self._make_tx_id("DEBIT", reference, metadata, tx_id),
            side="DEBIT",
            amount_inr=amt,
            balance_after_inr=self._balance_inr,
            reference=reference,
            metadata=dict(metadata or {}),
        )
        self._transactions.append(tx)
        if self._on_transaction is not None:
            self._on_transaction(tx)
        return tx

    def credit(
        self,
        amount_inr: float,
        reference: str,
        metadata: dict[str, Any] | None = None,
        tx_id: str | None = None,
    ) -> WalletTransaction:
        amt = round(float(amount_inr), 2)
        if amt < 0:
            raise ValueError("Credit amount must be non-negative.")
        self._balance_inr = round(self._balance_inr + amt, 2)
        tx = WalletTransaction(
            tx_id=self._make_tx_id("CREDIT", reference, metadata, tx_id),
            side="CREDIT",
            amount_inr=amt,
            balance_after_inr=self._balance_inr,
            reference=reference,
            metadata=dict(metadata or {}),
        )
        self._transactions.append(tx)
        if self._on_transaction is not None:
            self._on_transaction(tx)
        return tx

    def transactions(self) -> list[WalletTransaction]:
        return list(self._transactions)
