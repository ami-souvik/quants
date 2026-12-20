"""
Purpose: Abstract Wallet interface and transaction record for cash management.
Reads: none.
Writes: none.
Called by: trader/ledger/paper_trade.py, trader/wallet/paper_wallet.py
Docs: docs/09-modules.md
"""
from __future__ import annotations

import hashlib
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")


def deterministic_id(namespace: str, *parts: object) -> str:
    """Build a stable, reproducible ID from domain parts (SHA-256 hex, 32 chars)."""
    raw = "|".join([namespace, *(str(p) for p in parts)])
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]


class InsufficientFundsError(ValueError):
    """Raised when a debit exceeds available wallet balance."""


@dataclass(frozen=True)
class WalletTransaction:
    tx_id: str
    side: str               # "DEBIT" | "CREDIT"
    amount_inr: float
    balance_after_inr: float
    reference: str
    timestamp_ist: str = field(default_factory=lambda: datetime.now(IST).isoformat())
    metadata: dict[str, Any] = field(default_factory=dict)


class Wallet(ABC):
    """Interface for portfolio cash operations (paper or live broker)."""

    @abstractmethod
    def balance(self) -> float:
        """Return available cash balance in INR."""

    @abstractmethod
    def can_afford(self, amount_inr: float) -> bool:
        """Return True if `amount_inr` can be debited without going negative."""

    @abstractmethod
    def debit(
        self,
        amount_inr: float,
        reference: str,
        metadata: dict[str, Any] | None = None,
    ) -> WalletTransaction:
        """Deduct `amount_inr` and record a DEBIT transaction."""

    @abstractmethod
    def credit(
        self,
        amount_inr: float,
        reference: str,
        metadata: dict[str, Any] | None = None,
    ) -> WalletTransaction:
        """Add `amount_inr` and record a CREDIT transaction."""

    @abstractmethod
    def transactions(self) -> list[WalletTransaction]:
        """Return chronological list of wallet transactions."""
