"""
Scorecard Agent (WS5): produces 6-dimension 1-5 scores, sourced thesis, risks, invalidation.
Weighted total and label are computed deterministically in ScorecardOutput.
"""
from __future__ import annotations

import json
import logging

from trader.agents.base import BaseAgent, _safe_format
from trader.agents.models import ScorecardOutput, TokenUsage, scorecard_fallback

logger = logging.getLogger(__name__)


class ScorecardAgent(BaseAgent):
    name = "scorecard"

    @property
    def model(self) -> str:  # type: ignore[override]
        return self.settings.agent_model_fundamentals

    def run(
        self,
        ticker: str,
        name: str,
        sector: str,
        news_output: dict,
        technical_output: dict,
        fundamentals_output: dict,
        bull_bear_output: dict,
    ) -> tuple[ScorecardOutput, TokenUsage, bool]:
        user_message = _safe_format(
            self._agent_prompt,
            ticker=ticker,
            name=name,
            sector=sector,
            news_output=json.dumps(news_output, default=str, indent=2),
            technical_output=json.dumps(technical_output, default=str, indent=2),
            fundamentals_output=json.dumps(fundamentals_output, default=str, indent=2),
            bull_bear_output=json.dumps(bull_bear_output, default=str, indent=2),
        )

        def call_fn():
            return self._call_model(
                user_message,
                model=self.model,
                temperature=0.1,
                response_model=ScorecardOutput,
            )

        def parse_fn(text: str) -> ScorecardOutput:
            return self._parse_output(text, ScorecardOutput)

        result, usage, valid = self._call_with_retry(call_fn, parse_fn)
        if not valid or result is None:
            logger.warning("[scorecard][%s] Falling back to safe scorecard", ticker)
            return scorecard_fallback(ticker), usage, False

        return result, usage, True
