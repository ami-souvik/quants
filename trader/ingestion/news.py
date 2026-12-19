"""
News ingestion: RSS feed fetching, ticker filtering, and news window tagging.

18 feeds across 4 sources (NSE, ET, Livemint, Business Standard), each tagged
with the agents that consume them. fetch_news_for_ticker pulls only the feeds
relevant to the calling agent — no wasted tokens on irrelevant sources.

No full article text is stored — headline + URL + 2-sentence summary only.
Results cached per (ticker, agent_name) in Redis with 1h TTL.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone, timedelta
from typing import Literal
from zoneinfo import ZoneInfo
from .cache import Cache

import feedparser

from trader.ingestion.dedup import deduplicate_articles

logger = logging.getLogger(__name__)

IST = ZoneInfo("Asia/Kolkata")
_NEWS_CACHE_TTL = 3600  # 1 hour
C = Cache(ttl=_NEWS_CACHE_TTL)
C_FEED = Cache(ttl=_NEWS_CACHE_TTL)

_LEGAL_SUFFIX_RE = re.compile(
    r"\s+(?:&?\s*co\.?|company|limited|ltd\.?|private|pvt\.?|corporation|corp\.?|incorporated|inc\.?|llp)$",
    re.IGNORECASE,
)
_SECONDARY_SUFFIX_RE = re.compile(
    r"\s+(?:india|industries|industry|enterprises|holdings|group|international|global)$",
    re.IGNORECASE,
)

NewsWindowTag = Literal["PRE_OPEN", "INTRADAY", "AFTER_CLOSE"]


# ─── Feed registry ────────────────────────────────────────────────────────────

@dataclass
class FeedConfig:
    url: str
    agents: list[str]   # which agents consume this feed
    priority: str       # CRITICAL | HIGH | MEDIUM
    note: str           # why this feed matters


# ── NSE Official Feeds (6) — always parse first; highest authority ─────────
NSE_FEEDS: dict[str, FeedConfig] = {
    "nse_financial_results": FeedConfig(
        url="https://nsearchives.nseindia.com/content/RSS/Financial_Results.xml",
        agents=["news_sentiment", "fundamentals"],
        priority="CRITICAL",
        note="Quarterly results beat/miss — single highest-signal event per stock.",
    ),
    "nse_board_meetings": FeedConfig(
        url="https://nsearchives.nseindia.com/content/RSS/Board_Meetings.xml",
        agents=["news_sentiment", "fundamentals"],
        priority="CRITICAL",
        note="Upcoming results dates, dividend decisions, capex announcements.",
    ),
    "nse_corporate_actions": FeedConfig(
        url="https://nsearchives.nseindia.com/content/RSS/Corporate_action.xml",
        agents=["technical", "fundamentals"],
        priority="CRITICAL",
        note="Dividends/splits/rights — cause price discontinuities; adjust OHLC.",
    ),
    "nse_announcements": FeedConfig(
        url="https://nsearchives.nseindia.com/content/RSS/Online_announcements.xml",
        agents=["news_sentiment"],
        priority="HIGH",
        note="Catch-all regulatory filings, investor presentations, press releases.",
    ),
    "nse_insider_trading": FeedConfig(
        url="https://nsearchives.nseindia.com/content/RSS/InsiderTrading.xml",
        agents=["fundamentals", "portfolio_manager"],
        priority="HIGH",
        note="Promoter/director BUYs = strongly bullish; SELLs are ambiguous.",
    ),
    "nse_shareholding_pattern": FeedConfig(
        url="https://nsearchives.nseindia.com/content/RSS/Shareholding_Pattern.xml",
        agents=["fundamentals"],
        priority="MEDIUM",
        note="Quarterly FII/DII/promoter holding changes — institutional conviction signal.",
    ),
}

# ── Economic Times Feeds (6) — primary text news source ───────────────────
ET_FEEDS: dict[str, FeedConfig] = {
    "et_markets": FeedConfig(
        url="https://economictimes.indiatimes.com/markets/rssfeeds/1977021501.cms",
        agents=["news_sentiment", "portfolio_manager"],
        priority="CRITICAL",
        note="Primary ET text feed — broadest Indian equity coverage. Filter by ticker in code.",
    ),
    "et_stocks": FeedConfig(
        url="https://economictimes.indiatimes.com/markets/stocks/rssfeeds/2146842.cms",
        agents=["news_sentiment"],
        priority="HIGH",
        note="Analyst upgrades/downgrades, block deals, bulk deals.",
    ),
    "et_company": FeedConfig(
        url="https://economictimes.indiatimes.com/news/company/rssfeeds/2143429.cms",
        agents=["news_sentiment", "fundamentals"],
        priority="HIGH",
        note="M&A, management changes, litigation — company-level material events.",
    ),
    "et_industry_banking": FeedConfig(
        url="https://economictimes.indiatimes.com/industry/banking/finance/rssfeeds/13358259.cms",
        agents=["fundamentals"],
        priority="HIGH",
        note="RBI/NPA/credit growth for HDFCBANK, ICICIBANK, AXISBANK, KOTAKBANK, BAJFINANCE.",
    ),
    "et_industry_energy": FeedConfig(
        url="https://economictimes.indiatimes.com/industry/energy/rssfeeds/13358350.cms",
        agents=["fundamentals"],
        priority="HIGH",
        note="Crude prices, refinery margins, new energy policy — for RELIANCE, ADANIENT.",
    ),
    "et_economy": FeedConfig(
        url="https://economictimes.indiatimes.com/news/economy/rssfeeds/1373380680.cms",
        agents=["fundamentals", "portfolio_manager"],
        priority="HIGH",
        note="RBI policy, GDP, inflation, fiscal data — macro context for PM final decision.",
    ),
}

# ── Livemint Feeds (2) — independent second source; dedup against ET ──────
LIVEMINT_FEEDS: dict[str, FeedConfig] = {
    "livemint_markets": FeedConfig(
        url="https://www.livemint.com/rss/markets",
        agents=["news_sentiment"],
        priority="HIGH",
        note="Second independent text source. Cosine-dedup against ET before passing to agents.",
    ),
    "livemint_companies": FeedConfig(
        url="https://www.livemint.com/rss/companies",
        agents=["news_sentiment", "fundamentals"],
        priority="HIGH",
        note="Often breaks Reliance/TCS/HDFC Bank company stories before ET.",
    ),
}

# ── Business Standard Feeds (4) — institutional angle; strong SEBI/RBI coverage
BS_FEEDS: dict[str, FeedConfig] = {
    "bs_stock_market": FeedConfig(
        url="https://www.business-standard.com/rss/markets-106.rss",
        agents=["news_sentiment"],
        priority="HIGH",
        note="Strong institutional angle — block deals, FII activity, analyst calls.",
    ),
    "bs_quarterly_results": FeedConfig(
        url="https://www.business-standard.com/rss/companies-101.rss",
        agents=["news_sentiment", "fundamentals"],
        priority="HIGH",
        note="Results analysis + management commentary — supplements NSE Financial Results.",
    ),
    "bs_finance": FeedConfig(
        url="https://www.business-standard.com/rss/finance-105.rss",
        agents=["fundamentals"],
        priority="MEDIUM",
        note="SEBI orders, RBI circulars — directly affects 6 banking/NBFC stocks.",
    ),
    "bs_economy": FeedConfig(
        url="https://www.business-standard.com/rss/economy-policy-102.rss",
        agents=["fundamentals", "portfolio_manager"],
        priority="MEDIUM",
        note="Policy, budget impact, GST — macro signals that move Nifty basket.",
    ),
}

# ── Master feed registry (18 feeds total) ─────────────────────────────────
ALL_FEEDS: dict[str, FeedConfig] = {
    **NSE_FEEDS,        # 6 feeds
    **ET_FEEDS,         # 6 feeds
    **LIVEMINT_FEEDS,   # 2 feeds
    **BS_FEEDS,         # 4 feeds
}

# Agent routing summary (for reference):
#   news_sentiment:  et_markets, et_stocks, et_company, livemint_markets,
#                    livemint_companies, bs_stock_market, bs_quarterly_results,
#                    nse_announcements, nse_financial_results, nse_board_meetings
#   fundamentals:    nse_financial_results, nse_board_meetings, nse_corporate_actions,
#                    nse_insider_trading, nse_shareholding_pattern,
#                    et_company, et_industry_banking, et_industry_energy, et_economy,
#                    bs_quarterly_results, bs_finance, bs_economy, livemint_companies
#   technical:       nse_corporate_actions
#   portfolio_manager: et_markets, et_economy, bs_economy, nse_insider_trading


def get_feeds_for_agent(agent_name: str) -> dict[str, FeedConfig]:
    """Return only the FeedConfig entries whose agents list includes agent_name."""
    return {k: v for k, v in ALL_FEEDS.items() if agent_name in v.agents}


# ─── Ticker alias table ────────────────────────────────────────────────────────

_TICKER_ALIASES: dict[str, list[str]] = {
    "HDFCBANK":   ["HDFC Bank", "HDFC"],
    "HINDUNILVR": ["HUL", "Hindustan Unilever"],
    "BHARTIARTL": ["Airtel", "Bharti"],
    "ICICIBANK":  ["ICICI Bank", "ICICI"],
    "KOTAKBANK":  ["Kotak Bank", "Kotak"],
    "AXISBANK":   ["Axis Bank"],
    "BAJFINANCE": ["Bajaj Finance", "BAF"],
    "ASIANPAINT": ["Asian Paints"],
    "ADANIENT":   ["Adani Enterprises", "Adani"],
    "RELIANCE":   ["RIL"],
    "INFY":       ["Infosys"],
    "LT":         ["L&T", "Larsen"],
    "MARUTI":     ["Maruti Suzuki", "MSIL"],
    "ITC":        ["ITC"],
    "TCS":        ["TCS", "Tata Consultancy"],
}


# ─── Parsing helpers ───────────────────────────────────────────────────────────

def _parse_published(entry: dict) -> datetime | None:
    """Parse the published date from a feedparser entry into a UTC-aware datetime."""
    parsed_time = entry.get("published_parsed") or entry.get("updated_parsed")
    if parsed_time:
        try:
            return datetime(*parsed_time[:6], tzinfo=timezone.utc)
        except Exception:
            pass
    for field_name in ("published", "updated"):
        raw = entry.get(field_name, "")
        if raw:
            try:
                from email.utils import parsedate_to_datetime
                return parsedate_to_datetime(raw).replace(tzinfo=timezone.utc)
            except Exception:
                pass
    return None


def _extract_summary(entry: dict) -> str:
    """Extract a ≤2 sentence summary from a feedparser entry. Strips HTML."""
    raw = entry.get("summary") or entry.get("description") or ""
    raw = re.sub(r"<[^>]+>", "", raw).strip()
    sentences = re.split(r"(?<=[.!?])\s+", raw)
    return " ".join(sentences[:2])[:500]



# NSE blocks feedparser's default "python-feedparser/..." User-Agent with a TCP reset.
# Using a realistic browser UA gets us through their CDN.
_BROWSER_UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0.0.0 Safari/537.36"
)
_NSE_UA = _BROWSER_UA  # alias for clarity


def _fetch_feed_entries(feed_key: str, cfg: FeedConfig) -> list[dict]:
    """Fetch and parse one RSS feed with per-feed 1h caching.

    NSE feeds require a browser-like User-Agent; all others use feedparser's default.
    On any error (connection reset, SSL, timeout, bad XML) returns [] and logs a warning.
    """
    cache_key = f"rss_feed:{feed_key}"
    cached = C_FEED._get(cache_key)
    if cached is not None:
        return cached

    try:
        ua = _NSE_UA if feed_key.startswith("nse_") else None
        feed = feedparser.parse(cfg.url, agent=ua) if ua else feedparser.parse(cfg.url)
    except Exception as e:
        logger.warning("RSS fetch FAILED [%s] url=%s error=%s", feed_key, cfg.url, e)
        return []

    if feed.bozo and feed.bozo_exception:
        logger.debug("Bozo feed [%s]: %s", feed_key, feed.bozo_exception)

    articles = []
    for entry in feed.entries:
        published_at = _parse_published(entry)
        if published_at is None:
            published_at = datetime.now(tz=timezone.utc)

        articles.append({
            "title":        entry.get("title", "").strip(),
            "url":          entry.get("link", ""),
            "source":       feed_key,
            "published_at": published_at,
            "summary":      _extract_summary(entry),
            "feed_key":     feed_key,
            "agent_tags":   cfg.agents,
            "priority":     cfg.priority,
        })
    if articles:
        C_FEED._set(cache_key, articles)
    return articles


def _generate_company_aliases(ticker: str, company_name: str) -> list[str]:
    """
    Build normalized aliases for any NSE company name (e.g.
    'Apollo Tyres Limited' -> ['Apollo Tyres'],
    'Balkrishna Industries Limited' -> ['Balkrishna Industries']).
    """
    aliases: list[str] = []
    seen: set[str] = set()

    def _add(val: str) -> None:
        clean = val.strip(" ,.-")
        low = clean.lower()
        if clean and len(clean) >= 3 and low not in seen and low != ticker.lower():
            seen.add(low)
            aliases.append(clean)

    for manual in _TICKER_ALIASES.get(ticker.upper(), []):
        _add(manual)

    if company_name:
        _add(company_name)
        cur = company_name.strip()
        for _ in range(3):
            stripped = _LEGAL_SUFFIX_RE.sub("", cur).strip(" ,.-")
            if stripped == cur or not stripped:
                break
            _add(stripped)
            cur = stripped
        # Also add variant without trailing generic industry word if >= 2 words remain
        base_words = cur.split()
        if len(base_words) >= 2:
            shorter = _SECONDARY_SUFFIX_RE.sub("", cur).strip(" ,.-")
            if shorter and shorter != cur and len(shorter) >= 4:
                _add(shorter)
    return aliases


def _term_in_text(term: str, text_lower: str) -> bool:
    t = term.strip().lower()
    if not t:
        return False
    # Use word-boundary regex for short symbols/aliases to prevent false positives
    # (e.g. 'LT' inside 'result', 'OIL' inside 'boiled', 'ITC' inside 'switch').
    if len(t) <= 4 and re.fullmatch(r"[a-z0-9&]+", t):
        return bool(re.search(rf"(?<![a-z0-9]){re.escape(t)}(?![a-z0-9])", text_lower))
    return t in text_lower


def _matches_ticker(article: dict, ticker: str, company_name: str) -> bool:
    """Return True if the article mentions this ticker, company name, or normalized alias."""
    text = f"{article.get('title', '')} {article.get('summary', '')}".lower()

    if _term_in_text(ticker, text):
        return True
    for alias in _generate_company_aliases(ticker, company_name):
        if _term_in_text(alias, text):
            return True
    return False


def _fetch_google_news_fallback(
    ticker: str,
    company_name: str,
    *,
    cutoff: datetime,
) -> list[dict]:
    """
    Fallback Google News RSS query for quiet/mid-cap NSE tickers when the 18 primary
    feeds return 0 matches. Returns [] cleanly on any error.
    """
    from urllib.parse import quote_plus

    aliases = _generate_company_aliases(ticker, company_name)
    # Prefer a concise alias (e.g. "Apollo Tyres" over "Apollo Tyres Limited") for better recall
    long_aliases = [a for a in aliases if len(a) >= 4]
    display_name = min(long_aliases, key=len) if long_aliases else (company_name or ticker)
    clean_query = f'"{display_name}" NSE stock'
    url = f"https://news.google.com/rss/search?q={quote_plus(clean_query)}&hl=en-IN&gl=IN&ceid=IN:en"
    cfg = FeedConfig(
        url=url,
        agents=["news_sentiment"],
        priority="MEDIUM",
        note="Google News RSS fallback for quiet NSE tickers",
    )
    try:
        feed = feedparser.parse(cfg.url, agent=_BROWSER_UA)
    except Exception as exc:
        logger.debug("[news][%s] Google News fallback failed: %s", ticker, exc)
        return []

    matched: list[dict] = []
    for entry in getattr(feed, "entries", []) or []:
        pub = _parse_published(entry)
        if pub is None:
            continue
        if pub.tzinfo is None:
            pub = pub.replace(tzinfo=timezone.utc)
        if pub < cutoff:
            continue
        art = {
            "title": entry.get("title", "").strip(),
            "url": entry.get("link", ""),
            "source": "google_news_rss",
            "published_at": pub,
            "summary": _extract_summary(entry),
            "feed_key": "google_news_rss",
            "agent_tags": ["news_sentiment"],
            "priority": "MEDIUM",
        }
        if _matches_ticker(art, ticker, company_name):
            matched.append(art)
    return matched


def _reference_now(trade_date: str | None) -> datetime:
    if trade_date:
        try:
            d = datetime.fromisoformat(trade_date[:10]).date()
            end_ist = datetime(d.year, d.month, d.day, 23, 59, 59, tzinfo=IST)
            return end_ist.astimezone(timezone.utc)
        except ValueError:
            pass
    return datetime.now(tz=timezone.utc)


def fetch_sector_news(
    sector: str,
    *,
    hours_back: int = 72,
    trade_date: str | None = None,
    limit: int = 5,
) -> list[dict]:
    """
    Fetch recent sector/macro headlines from the cached industry & economy RSS feeds
    so FundamentalsAgent receives real sector context even when ticker-specific news is quiet.
    """
    sec_l = (sector or "").lower()
    if any(k in sec_l for k in ("bank", "financ", "nbfc", "insur")):
        feed_keys = ("et_industry_banking", "bs_finance", "et_economy")
    elif any(k in sec_l for k in ("energy", "oil", "gas", "power", "petro")):
        feed_keys = ("et_industry_energy", "et_economy", "bs_economy")
    else:
        feed_keys = ("et_markets", "et_economy", "bs_economy")

    now_utc = _reference_now(trade_date)
    cutoff = now_utc - timedelta(hours=hours_back)
    articles: list[dict] = []
    for fk in feed_keys:
        cfg = ALL_FEEDS.get(fk)
        if not cfg:
            continue
        for art in _fetch_feed_entries(fk, cfg):
            pub = art["published_at"]
            if pub.tzinfo is None:
                pub = pub.replace(tzinfo=timezone.utc)
            if cutoff <= pub <= now_utc:
                articles.append(art)

    deduped = deduplicate_articles(articles)
    deduped.sort(key=lambda a: a["published_at"], reverse=True)
    return [
        {
            **a,
            "published_at": a["published_at"].isoformat()
            if not isinstance(a["published_at"], str) else a["published_at"],
        }
        for a in deduped[:limit]
    ]


# ─── Public API ───────────────────────────────────────────────────────────────

def fetch_news_for_ticker(
    ticker: str,
    company_name: str,
    agent_name: str,
    hours_back: int = 72,
    *,
    trade_date: str | None = None,
    use_google_fallback: bool = True,
) -> list[dict]:
    """
    Fetch and filter news articles for a given ticker, scoped to a specific agent.

    Steps:
    1. Pull only feeds assigned to agent_name (per-feed 1h cached)
    2. Filter via ticker symbol, manual aliases, and normalized company-name aliases
    3. Keep articles in [cutoff, ref_now] (default last 72h anchored to trade_date or now)
    4. If 0 matches and `use_google_fallback=True`, query Google News RSS as fallback
    5. Deduplicate (similarity threshold 0.85), attach `age_hours`, return top 8
    """
    cache_key = f"news:{ticker}:{agent_name}:{hours_back}:{trade_date or 'now'}"
    cached = C._get(cache_key)
    if cached is not None:
        logger.debug("News cache hit: %s", cache_key)
        return cached

    agent_feeds = get_feeds_for_agent(agent_name)
    if not agent_feeds:
        logger.warning("No feeds configured for agent '%s'", agent_name)
        return []

    ref_now = _reference_now(trade_date)
    cutoff = ref_now - timedelta(hours=hours_back)

    all_articles: list[dict] = []
    feed_stats: dict[str, int] = {}
    for feed_key, cfg in agent_feeds.items():
        entries = _fetch_feed_entries(feed_key, cfg)
        matched = []
        for article in entries:
            pub = article["published_at"]
            if pub.tzinfo is None:
                pub = pub.replace(tzinfo=timezone.utc)
            if cutoff <= pub <= ref_now and _matches_ticker(article, ticker, company_name):
                matched.append(article)
                all_articles.append(article)
        feed_stats[feed_key] = len(matched)

    if not all_articles and use_google_fallback and agent_name == "news_sentiment":
        fb_articles = _fetch_google_news_fallback(ticker, company_name, cutoff=cutoff)
        if fb_articles:
            all_articles.extend(fb_articles)
            feed_stats["google_news_rss"] = len(fb_articles)

    pre_dedup = len(all_articles)
    deduped = deduplicate_articles(all_articles)
    deduped.sort(key=lambda a: a["published_at"], reverse=True)
    result = deduped[:8]

    hit_feeds = [f"{k}={v}" for k, v in feed_stats.items() if v > 0]
    logger.info(
        "[news][%s] agent=%s feeds=%d raw=%d post_dedup=%d returned=%d | hits: %s",
        ticker, agent_name, len(agent_feeds), pre_dedup,
        len(deduped), len(result),
        (", ".join(hit_feeds) if hit_feeds else "none"),
    )

    serialisable: list[dict] = []
    for a in result:
        pub = a["published_at"]
        if isinstance(pub, str):
            pub_dt = datetime.fromisoformat(pub)
            pub_iso = pub
        else:
            pub_dt = pub if pub.tzinfo is not None else pub.replace(tzinfo=timezone.utc)
            pub_iso = pub_dt.isoformat()
        age_hours = round(max(0.0, (ref_now - pub_dt).total_seconds() / 3600.0), 1)
        serialisable.append({**a, "published_at": pub_iso, "age_hours": age_hours})

    C._set(cache_key, serialisable)
    return serialisable


def get_news_window_tag(published_at: datetime) -> NewsWindowTag:
    """
    Map an article's publication time to a trading window tag (IST-based).

    Kirtac & Germano (2024) timing rules:
      Before 09:00 IST  → PRE_OPEN    (trade at today's open)
      09:00–15:30 IST   → INTRADAY    (exit tomorrow's close)
      After  15:30 IST  → AFTER_CLOSE (enter tomorrow's open)
    """
    if published_at.tzinfo is None:
        published_at = published_at.replace(tzinfo=timezone.utc)

    ist_time = published_at.astimezone(IST).time()

    from datetime import time as dtime
    if ist_time < dtime(9, 0):
        return "PRE_OPEN"
    elif ist_time <= dtime(15, 30):
        return "INTRADAY"
    else:
        return "AFTER_CLOSE"
