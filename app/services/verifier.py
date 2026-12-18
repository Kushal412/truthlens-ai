from collections import defaultdict
from difflib import SequenceMatcher
from functools import lru_cache
from urllib.parse import urlparse
import re

import requests
from flask import current_app

FACTCHECK_ENDPOINT = "https://factchecktools.googleapis.com/v1alpha1/claims:search"
GDELT_ENDPOINT = "https://api.gdeltproject.org/api/v2/doc/doc"
_nli_objects = None


def _tokens(text):
    return {word for word in re.findall(r"[a-z0-9]{3,}", (text or "").lower())}


def _similarity(left, right):
    a, b = _tokens(left), _tokens(right)
    overlap = len(a & b) / max(1, len(a | b))
    sequence = SequenceMatcher(None, (left or "").lower(), (right or "").lower()).ratio()
    return max(overlap, sequence * 0.88)


def _rating_to_verdict(rating):
    value = (rating or "").lower()
    if any(term in value for term in ("pants on fire", "false", "incorrect", "fake", "not true", "not accurate", "misleading")):
        return "contradicted"
    if any(term in value for term in ("mostly true", "true", "correct", "accurate", "verified")):
        return "credible"
    if any(term in value for term in ("half true", "partly true", "mixed", "partially", "needs context")):
        return "mixed"
    return "unverified"


def _google_fact_checks(claim):
    api_key = current_app.config.get("GOOGLE_FACTCHECK_API_KEY")
    if not api_key:
        return []
    try:
        response = requests.get(
            FACTCHECK_ENDPOINT,
            params={"key": api_key, "query": claim[:450], "languageCode": "en", "pageSize": 8},
            timeout=current_app.config["REQUEST_TIMEOUT"],
        )
        response.raise_for_status()
        payload = response.json()
    except Exception:
        return []

    matches = []
    for item in payload.get("claims", []):
        claim_text = item.get("text", "")
        match_score = _similarity(claim, claim_text)
        for review in item.get("claimReview", []):
            matches.append({
                "claim_text": claim_text,
                "match_score": round(match_score, 3),
                "publisher": (review.get("publisher") or {}).get("name", "Fact-check publisher"),
                "rating": review.get("textualRating", "Rating unavailable"),
                "review_title": review.get("title", "Fact-check review"),
                "review_url": review.get("url", ""),
                "review_date": review.get("reviewDate", ""),
                "verdict": _rating_to_verdict(review.get("textualRating", "")),
            })
    return sorted(matches, key=lambda item: item["match_score"], reverse=True)


def _search_articles(claim):
    # Use a compact phrase; the query is only for evidence discovery, not verdict generation.
    words = [word for word in re.findall(r"[A-Za-z0-9']+", claim) if len(word) > 2]
    query = " ".join(words[:14])
    if not query:
        return []
    try:
        response = requests.get(
            GDELT_ENDPOINT,
            params={"query": query, "mode": "ArtList", "format": "json", "maxrecords": 12, "timespan": "7d", "sort": "HybridRel"},
            timeout=current_app.config["REQUEST_TIMEOUT"],
            headers={"User-Agent": "TruthLensAI/1.0 (student research project)"},
        )
        response.raise_for_status()
        return response.json().get("articles", [])
    except Exception:
        return []


def _extract_article_text(url):
    try:
        response = requests.get(
            url,
            timeout=current_app.config["REQUEST_TIMEOUT"],
            headers={"User-Agent": "Mozilla/5.0 (compatible; TruthLensAI/1.0)"},
            allow_redirects=True,
        )
        response.raise_for_status()
        if "text/html" not in response.headers.get("Content-Type", "").lower():
            return ""
        try:
            import trafilatura
            text = trafilatura.extract(response.text, include_comments=False, include_tables=False)
            if text:
                return text[:7000]
        except ImportError:
            pass
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(response.text, "html.parser")
        for node in soup(["script", "style", "nav", "footer", "header", "aside"]):
            node.decompose()
        return soup.get_text(" ", strip=True)[:7000]
    except Exception:
        return ""


def _load_nli():
    global _nli_objects
    if _nli_objects is not None:
        return _nli_objects
    if not current_app.config.get("ENABLE_NLI"):
        return None
    try:
        import torch
        from transformers import AutoModelForSequenceClassification, AutoTokenizer
        name = current_app.config["NLI_MODEL_NAME"]
        tokenizer = AutoTokenizer.from_pretrained(name)
        model = AutoModelForSequenceClassification.from_pretrained(name)
        model.eval()
        _nli_objects = (torch, tokenizer, model)
        return _nli_objects
    except Exception:
        return None


def _nli_scores(premise, hypothesis):
    objects = _load_nli()
    if not objects:
        return None
    torch, tokenizer, model = objects
    try:
        inputs = tokenizer(premise[:1800], hypothesis[:500], return_tensors="pt", truncation=True, max_length=512)
        with torch.no_grad():
            logits = model(**inputs).logits[0]
            probabilities = torch.softmax(logits, dim=-1).tolist()
        labels = model.config.id2label
        mapped = {str(labels.get(index, labels.get(str(index), index))).lower(): float(score) for index, score in enumerate(probabilities)}
        # DeBERTa NLI model uses contradiction / entailment / neutral labels.
        return {
            "contradiction": next((v for k, v in mapped.items() if "contrad" in k), 0.0),
            "entailment": next((v for k, v in mapped.items() if "entail" in k), 0.0),
            "neutral": next((v for k, v in mapped.items() if "neutral" in k), 0.0),
        }
    except Exception:
        return None


def _article_evidence(claim):
    articles = _search_articles(claim)
    evidence = []
    seen_domains = set()
    analyzed = 0
    max_articles = current_app.config["MAX_ARTICLES_TO_ANALYZE"]
    for item in articles:
        url = item.get("url", "")
        domain = item.get("domain") or urlparse(url).netloc.replace("www.", "")
        title = item.get("title", "")
        if not url or not title or domain in seen_domains:
            continue
        seen_domains.add(domain)
        # The title is shown as discovery evidence even when article extraction fails.
        text = _extract_article_text(url)
        if not text:
            continue
        analyzed += 1
        scores = _nli_scores(text, claim) if current_app.config.get("ENABLE_NLI") else None
        relationship = "not_assessed"
        if scores:
            best = max(scores, key=scores.get)
            if scores[best] >= 0.70 and best in {"entailment", "contradiction"}:
                relationship = best
        evidence.append({
            "title": title,
            "url": url,
            "domain": domain,
            "relationship": relationship,
            "scores": {key: round(value, 3) for key, value in scores.items()} if scores else None,
            "excerpt": re.sub(r"\s+", " ", text[:360]).strip(),
        })
        if analyzed >= max_articles:
            break
    return evidence


def verify_claim(claim):
    fact_checks = _google_fact_checks(claim)
    related_reviews = [review for review in fact_checks if review["review_url"] and review["match_score"] >= 0.42]
    matched = next((review for review in fact_checks if review["match_score"] >= 0.78 and review["verdict"] != "unverified"), None)
    evidence = _article_evidence(claim)

    if matched:
        verdict = matched["verdict"]
        confidence = min(0.94, 0.72 + (matched["match_score"] - 0.78) * 0.8)
        summary = f"A closely matching claim has an existing fact-check review from {matched['publisher']}, rated '{matched['rating']}'. Read the original review before sharing the claim."
        basis = "matched_fact_check"
    else:
        support_domains = {item["domain"] for item in evidence if item["relationship"] == "entailment"}
        contradiction_domains = {item["domain"] for item in evidence if item["relationship"] == "contradiction"}
        if len(support_domains) >= 2 and len(contradiction_domains) >= 2:
            verdict, confidence = "mixed", 0.66
            summary = "Retrieved reports contain evidence pointing in different directions. The claim may be missing context or combining multiple facts."
            basis = "conflicting_nli_evidence"
        elif len(support_domains) >= 2:
            verdict, confidence = "credible", 0.72
            summary = "The claim is supported by relevant content from multiple distinct news domains. This is corroboration, not a guarantee; inspect the linked reports and their publication dates."
            basis = "multi_source_nli_support"
        elif len(contradiction_domains) >= 2:
            verdict, confidence = "contradicted", 0.72
            summary = "Relevant content from multiple distinct news domains contradicts the claim. Review the cited reports to understand the context."
            basis = "multi_source_nli_contradiction"
        else:
            verdict, confidence = "unverified", 0.0
            if not current_app.config.get("ENABLE_NLI"):
                summary = "No sufficiently close existing fact-check was found. News search may find related coverage, but the NLI evidence model is not enabled, so there is not enough evidence for a truth verdict."
            elif not evidence:
                summary = "The system could not retrieve enough readable article evidence to assess this claim. It remains unverified."
            else:
                summary = "The retrieved article content did not provide sufficiently strong, independent evidence in one direction. The claim remains unverified."
            basis = "insufficient_evidence"

    return {
        "verdict": verdict,
        "confidence": round(confidence, 3),
        "summary": summary,
        "basis": basis,
        "fact_checks": related_reviews[:5],
        "evidence": evidence,
        "evidence_domains": len({item["domain"] for item in evidence}),
        "disclaimer": "Automated analysis can make mistakes. Check the original sources, dates, geography, and context before acting on or sharing a claim.",
    }
