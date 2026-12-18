from datetime import datetime, timezone
from functools import lru_cache
from urllib.parse import quote
import re
import time

import feedparser
import requests
from flask import current_app

GDELT_ENDPOINT = "https://api.gdeltproject.org/api/v2/doc/doc"
NEWSAPI_ENDPOINT = "https://newsapi.org/v2"

RSS_FEEDS = {
    "india": [
        ("The Hindu", "https://www.thehindu.com/feeder/default.rss"),
        ("The Indian Express", "https://indianexpress.com/feed/"),
        ("BBC India", "https://feeds.bbci.co.uk/news/world/asia/india/rss.xml"),
    ],
    "world": [
        ("BBC World", "https://feeds.bbci.co.uk/news/world/rss.xml"),
        ("NPR World", "https://feeds.npr.org/1004/rss.xml"),
        ("DW News", "https://rss.dw.com/rdf/rss-en-all"),
    ],
}

CATEGORY_TERMS = {
    "technology": "technology OR artificial intelligence OR science",
    "business": "business OR economy OR markets",
    "sports": "sports OR cricket OR football",
    "health": "health OR medicine OR public health",
    "politics": "election OR parliament OR government OR policy",
    "entertainment": "film OR entertainment OR music",
}

_cache = {}


def _clean_text(value):
    return re.sub(r"\s+", " ", str(value or "")).strip()


def _normalise_article(title, url, source, published="", summary="", image=""):
    if not title or not url:
        return None
    return {
        "title": _clean_text(title),
        "url": url,
        "source": _clean_text(source) or "News source",
        "published_at": _clean_text(published),
        "summary": _clean_text(summary)[:420],
        "image": image or "",
    }


def _fetch_newsapi(region, category, limit):
    key = current_app.config.get("NEWSAPI_KEY")
    if not key:
        return []
    params = {"apiKey": key, "pageSize": min(limit, 100), "language": "en"}
    if region == "india":
        params.update({"country": "in"})
        if category and category != "all":
            params["category"] = category if category in {"business", "entertainment", "health", "science", "sports", "technology"} else "general"
        endpoint = f"{NEWSAPI_ENDPOINT}/top-headlines"
    else:
        # NewsAPI does not offer a country='world' selector; use its global search endpoint.
        params.update({"q": CATEGORY_TERMS.get(category, "world news") if category != "all" else "world news", "sortBy": "publishedAt"})
        endpoint = f"{NEWSAPI_ENDPOINT}/everything"
    response = requests.get(endpoint, params=params, timeout=current_app.config["REQUEST_TIMEOUT"])
    response.raise_for_status()
    payload = response.json()
    return [
        article for article in (
            _normalise_article(
                item.get("title"), item.get("url"), (item.get("source") or {}).get("name", "NewsAPI"),
                item.get("publishedAt", ""), item.get("description", ""), item.get("urlToImage", ""),
            )
            for item in payload.get("articles", [])
        ) if article
    ]


def _fetch_gdelt(region, category, limit):
    if region == "india":
        query = "sourcecountry:india"
    else:
        query = "sourcelang:english"
    if category and category != "all":
        query += " " + CATEGORY_TERMS.get(category, category)
    params = {
        "query": query,
        "mode": "ArtList",
        "format": "json",
        "maxrecords": min(limit, 50),
        "timespan": "24h",
        "sort": "DateDesc",
    }
    response = requests.get(GDELT_ENDPOINT, params=params, timeout=current_app.config["REQUEST_TIMEOUT"], headers={"User-Agent": "TruthLensAI/1.0 (student research project)"})
    response.raise_for_status()
    payload = response.json()
    return [
        article for article in (
            _normalise_article(
                item.get("title"), item.get("url"), item.get("domain", "GDELT"),
                item.get("seendate", ""), item.get("excerpt", ""), item.get("socialimage", ""),
            )
            for item in payload.get("articles", [])
        ) if article
    ]


def _fetch_rss(region, category, limit):
    items = []
    for source, feed_url in RSS_FEEDS.get(region, RSS_FEEDS["world"]):
        try:
            parsed = feedparser.parse(feed_url)
            for entry in parsed.entries[: max(8, limit)]:
                title = entry.get("title", "")
                summary = entry.get("summary", "")
                if category and category != "all":
                    combined = (title + " " + summary).lower()
                    terms = CATEGORY_TERMS.get(category, category).replace(" OR ", " ").split()
                    if not any(term in combined for term in terms):
                        continue
                published = entry.get("published", entry.get("updated", ""))
                items.append(_normalise_article(title, entry.get("link", ""), source, published, summary))
        except Exception:
            continue
    return [item for item in items if item]


def _dedupe(articles, limit):
    seen = set()
    results = []
    for article in articles:
        key = article["url"].split("?")[0].rstrip("/").lower()
        if key and key not in seen:
            seen.add(key)
            results.append(article)
        if len(results) >= limit:
            break
    return results


def fetch_headlines(region="india", category="all", limit=18, force_refresh=False):
    region = region if region in {"india", "world"} else "india"
    category = category if category in {"all", *CATEGORY_TERMS.keys()} else "all"
    limit = max(1, min(int(limit), current_app.config["MAX_HEADLINES"]))
    cache_key = (region, category, limit)
    now = time.time()
    if not force_refresh and cache_key in _cache and now - _cache[cache_key][0] < 300:
        return _cache[cache_key][1]

    errors = []
    sources_used = []
    articles = []
    for label, loader in (("NewsAPI", _fetch_newsapi), ("GDELT", _fetch_gdelt), ("RSS", _fetch_rss)):
        try:
            batch = loader(region, category, limit)
            if batch:
                articles.extend(batch)
                sources_used.append(label)
                if len(_dedupe(articles, limit)) >= min(8, limit):
                    break
        except Exception as exc:
            errors.append(f"{label}: {type(exc).__name__}")

    results = _dedupe(articles, limit)
    data = {
        "region": region,
        "category": category,
        "articles": results,
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "providers": sources_used,
        "warning": "No live news provider returned results. Check your connection or API settings." if not results else None,
        "provider_errors": errors,
    }
    _cache[cache_key] = (now, data)
    return data


def search_topic(topic, region="india", limit=12):
    """Search recent coverage of a topic without treating the topic as a claim."""
    topic = _clean_text(topic)[:160]
    region = region if region in {"india", "world"} else "india"
    limit = max(1, min(int(limit), 20))
    if not topic:
        return {"region": region, "query": topic, "articles": [], "providers": [], "warning": "Enter a topic to search."}

    articles = []
    providers = []
    errors = []

    # GDELT supports free-text topic searches without requiring an API key.
    try:
        query = f'"{topic}"'
        query += " sourcecountry:india" if region == "india" else " sourcelang:english"
        response = requests.get(
            GDELT_ENDPOINT,
            params={
                "query": query, "mode": "ArtList", "format": "json",
                "maxrecords": limit, "timespan": "14d", "sort": "DateDesc",
            },
            timeout=current_app.config["REQUEST_TIMEOUT"],
            headers={"User-Agent": "TruthLensAI/1.0 (student research project)"},
        )
        response.raise_for_status()
        payload = response.json()
        articles.extend(
            item for item in (
                _normalise_article(
                    row.get("title"), row.get("url"), row.get("domain", "GDELT"),
                    row.get("seendate", ""), row.get("excerpt", ""), row.get("socialimage", ""),
                ) for row in payload.get("articles", [])
            ) if item
        )
        if articles:
            providers.append("GDELT topic search")
    except Exception as exc:
        errors.append(f"GDELT: {type(exc).__name__}")

    # RSS is a useful fallback when GDELT is temporarily unavailable.
    if len(articles) < min(5, limit):
        try:
            terms = [term for term in re.findall(r"[a-z0-9]+", topic.lower()) if len(term) > 2]
            rss_items = _fetch_rss(region, "all", max(limit * 3, 20))
            matches = [item for item in rss_items if any(term in (item["title"] + " " + item["summary"]).lower() for term in terms)]
            if matches:
                articles.extend(matches)
                providers.append("RSS topic search")
        except Exception as exc:
            errors.append(f"RSS: {type(exc).__name__}")

    results = _dedupe(articles, limit)
    return {
        "region": region,
        "query": topic,
        "articles": results,
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "providers": providers,
        "warning": None if results else "No recent matching articles were found. Try a broader topic or switch the region.",
        "provider_errors": errors,
    }
