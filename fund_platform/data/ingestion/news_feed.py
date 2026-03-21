"""News ingestion with basic rule-based sentiment scoring."""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse

try:
    import httpx
    HAS_HTTPX = True
except ImportError:
    HAS_HTTPX = False

from fund_platform.core.config import settings
from fund_platform.core.logging import logger


# Lightweight rule-based sentiment lexicon
POSITIVE_WORDS = {
    "beats", "beat", "exceeds", "exceeded", "surges", "surged", "rallies", "rallied",
    "upgrade", "upgraded", "outperform", "buy", "strong", "growth", "profit",
    "record", "breakthrough", "partnership", "acquisition", "dividend",
    "bullish", "optimistic", "positive", "gains", "gained", "rises", "rose",
}
NEGATIVE_WORDS = {
    "misses", "missed", "falls", "fell", "drops", "dropped", "downgrade", "downgraded",
    "underperform", "sell", "weak", "loss", "decline", "declined", "warning",
    "investigation", "lawsuit", "recall", "layoffs", "bearish", "pessimistic",
    "negative", "slump", "slumped", "crash", "crashing",
}


class NewsItem:
    def __init__(
        self,
        headline: str,
        source: str = "",
        url: str = "",
        published_at: Optional[datetime] = None,
        symbols: Optional[List[str]] = None,
        summary: str = "",
    ):
        self.headline = headline
        self.source = source
        self.url = url
        self.published_at = published_at or datetime.utcnow()
        self.symbols = symbols or []
        self.summary = summary
        self.sentiment_score = self._score_sentiment(headline + " " + summary)
        self.sentiment_label = self._label(self.sentiment_score)
        self.id = hashlib.md5(url.encode() or headline.encode()).hexdigest()

    def _score_sentiment(self, text: str) -> float:
        words = set(re.findall(r"\b\w+\b", text.lower()))
        pos = len(words & POSITIVE_WORDS)
        neg = len(words & NEGATIVE_WORDS)
        total = pos + neg
        if total == 0:
            return 0.0
        return round((pos - neg) / total, 3)

    def _label(self, score: float) -> str:
        if score > 0.1:
            return "positive"
        if score < -0.1:
            return "negative"
        return "neutral"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "headline": self.headline,
            "source": self.source,
            "url": self.url,
            "published_at": self.published_at.isoformat(),
            "symbols": self.symbols,
            "sentiment_score": self.sentiment_score,
            "sentiment_label": self.sentiment_label,
            "summary": self.summary,
        }


class NewsFeedIngester:
    """Fetches news from multiple free/paid sources."""

    def __init__(self):
        self._seen_ids: set = set()
        self._cache: List[NewsItem] = []

    def fetch_yahoo_rss(self, symbol: str) -> List[NewsItem]:
        """Scrape Yahoo Finance RSS feed for a symbol (no API key needed)."""
        if not HAS_HTTPX:
            return []
        try:
            url = f"https://feeds.finance.yahoo.com/rss/2.0/headline?s={symbol}&region=US&lang=en-US"
            resp = httpx.get(url, timeout=10, follow_redirects=True)
            items = []
            # Simple XML parse (avoid lxml dependency)
            for item_match in re.finditer(r"<item>(.*?)</item>", resp.text, re.DOTALL):
                chunk = item_match.group(1)
                title = re.search(r"<title>(.*?)</title>", chunk, re.DOTALL)
                link = re.search(r"<link>(.*?)</link>", chunk, re.DOTALL)
                desc = re.search(r"<description>(.*?)</description>", chunk, re.DOTALL)
                pubdate = re.search(r"<pubDate>(.*?)</pubDate>", chunk, re.DOTALL)

                if not title:
                    continue
                headline = re.sub(r"<[^>]+>", "", title.group(1)).strip()
                url_ = link.group(1).strip() if link else ""
                summary = re.sub(r"<[^>]+>", "", desc.group(1)).strip() if desc else ""

                pub_at = None
                if pubdate:
                    try:
                        from email.utils import parsedate_to_datetime
                        pub_at = parsedate_to_datetime(pubdate.group(1).strip()).replace(tzinfo=None)
                    except Exception:
                        pass

                ni = NewsItem(
                    headline=headline,
                    source="Yahoo Finance",
                    url=url_,
                    published_at=pub_at,
                    symbols=[symbol],
                    summary=summary[:300],
                )
                if ni.id not in self._seen_ids:
                    self._seen_ids.add(ni.id)
                    items.append(ni)
            return items
        except Exception as exc:
            logger.debug(f"Yahoo RSS failed for {symbol}: {exc}")
            return []

    def fetch_newsapi(self, query: str, max_results: int = 20) -> List[NewsItem]:
        """Fetch from NewsAPI (requires API key)."""
        if not settings.news_api_key or not HAS_HTTPX:
            return []
        try:
            url = "https://newsapi.org/v2/everything"
            params = {
                "q": query,
                "apiKey": settings.news_api_key,
                "sortBy": "publishedAt",
                "pageSize": max_results,
                "language": "en",
            }
            resp = httpx.get(url, params=params, timeout=10)
            data = resp.json()
            items = []
            for article in data.get("articles", []):
                ni = NewsItem(
                    headline=article.get("title", ""),
                    source=article.get("source", {}).get("name", ""),
                    url=article.get("url", ""),
                    published_at=datetime.fromisoformat(
                        article.get("publishedAt", "").replace("Z", "+00:00")
                    ).replace(tzinfo=None) if article.get("publishedAt") else None,
                    summary=article.get("description", "")[:300],
                )
                if ni.id not in self._seen_ids:
                    self._seen_ids.add(ni.id)
                    items.append(ni)
            return items
        except Exception as exc:
            logger.warning(f"NewsAPI failed: {exc}")
            return []

    def fetch_all_for_watchlist(self, symbols: List[str]) -> List[NewsItem]:
        """Aggregate news for all watchlist symbols."""
        all_items: List[NewsItem] = []
        for symbol in symbols:
            items = self.fetch_yahoo_rss(symbol)
            all_items.extend(items)
            if settings.news_api_key:
                items2 = self.fetch_newsapi(symbol, max_results=5)
                all_items.extend(items2)

        # Sort by recency
        all_items.sort(key=lambda x: x.published_at, reverse=True)
        self._cache = all_items[:200]  # keep most recent 200
        return self._cache

    def get_sentiment_summary(self, symbols: List[str], hours: int = 24) -> Dict[str, Any]:
        """Aggregate sentiment per symbol over recent hours."""
        cutoff = datetime.utcnow() - timedelta(hours=hours)
        summary: Dict[str, Any] = {}
        for sym in symbols:
            relevant = [
                item for item in self._cache
                if sym in item.symbols and item.published_at > cutoff
            ]
            if not relevant:
                summary[sym] = {"count": 0, "avg_sentiment": 0.0, "label": "neutral"}
                continue
            avg = sum(i.sentiment_score for i in relevant) / len(relevant)
            summary[sym] = {
                "count": len(relevant),
                "avg_sentiment": round(avg, 3),
                "label": "positive" if avg > 0.1 else "negative" if avg < -0.1 else "neutral",
                "headlines": [i.headline for i in relevant[:3]],
            }
        return summary


news_ingester = NewsFeedIngester()
