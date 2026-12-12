# 12 · Evaluation Protocol

> Answers: How to evaluate autopilot performance safely after the shakedown period.  
> Verified against commit: `e433379` (Phase 5)

1. **Shakedown (Weeks 1–2)**: Verify plumbing, fills, exits, and Slack digests. Judge nothing about returns.
2. **Freeze configuration**: Lock prompts, models, and gate defaults and record the version. Any change starts a new evaluation window.
3. **Minimum sample**: Read results only after **≥ 60 trading days** AND **≥ 50 closed trades**.
4. **Baselines**: Compare against Nifty 50 TRI and a rules-only baseline instance (`INSTANCE_ID=rules_baseline`) using the same engine and gate without LLMs.
5. **Outlier & interval checks**: Report results with the top trade removed and inspect mean R per trade.
6. **No historical LLM replay**: Never backtest LLMs on past dates they may have seen in training data.
