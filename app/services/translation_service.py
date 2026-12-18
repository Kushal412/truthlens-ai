"""Optional Google Cloud Translation (Basic v2) integration for Kannada UI content.

The API key stays on the Flask server. When no key is configured or translation
fails, original text is preserved and the API returns a clear warning instead
of pretending that the content was translated.
"""

from copy import deepcopy
from html import unescape

import requests
from flask import current_app

TRANSLATE_ENDPOINT = "https://translation.googleapis.com/language/translate/v2"


def contains_kannada(text):
    return any("\u0c80" <= char <= "\u0cff" for char in str(text or ""))


def translate_texts(texts, target_language="kn", source_language=None):
    """Translate a list of strings. Returns (texts, success, error_message)."""
    originals = [str(value or "") for value in texts]
    if (target_language == "en" and source_language != "kn") or not any(value.strip() for value in originals):
        return originals, True, None

    api_key = current_app.config.get("GOOGLE_TRANSLATE_API_KEY", "")
    if not api_key:
        return originals, False, "Kannada translation is not configured. Add GOOGLE_TRANSLATE_API_KEY to your .env file."

    translated = []
    timeout = current_app.config.get("REQUEST_TIMEOUT", 12)
    try:
        # Translation Basic v2 accepts up to 128 strings per request.
        for offset in range(0, len(originals), 100):
            batch = originals[offset:offset + 100]
            params = {"key": api_key}
            if source_language:
                params["source"] = source_language
            body = {"q": batch, "target": target_language, "format": "text"}
            response = requests.post(TRANSLATE_ENDPOINT, params=params, json=body, timeout=timeout)
            response.raise_for_status()
            items = response.json().get("data", {}).get("translations", [])
            if len(items) != len(batch):
                raise ValueError("Translation provider returned an incomplete response.")
            translated.extend(unescape(item.get("translatedText", batch[index])) for index, item in enumerate(items))
        return translated, True, None
    except Exception as exc:
        current_app.logger.warning("Kannada translation failed: %s", type(exc).__name__)
        return originals, False, "Kannada translation is temporarily unavailable. The original English text is shown."


def localize_news_data(data, language="en"):
    """Add localized title/summary fields while preserving originals and URLs."""
    result = deepcopy(data)
    result["language"] = language
    result["translation_available"] = language == "en"
    result["translation_message"] = None
    if language != "kn":
        return result

    articles = result.get("articles", [])
    texts = []
    slots = []
    for index, article in enumerate(articles):
        texts.append(article.get("title", ""))
        slots.append((index, "display_title"))
        if article.get("summary"):
            texts.append(article.get("summary", ""))
            slots.append((index, "display_summary"))
    outputs, success, error = translate_texts(texts, "kn")
    for (index, field), value in zip(slots, outputs):
        articles[index][field] = value
    for article in articles:
        article.setdefault("display_title", article.get("title", ""))
        article.setdefault("display_summary", article.get("summary", ""))
    result["translation_available"] = success
    result["translation_message"] = error
    return result


def localize_verification_result(result, language="en"):
    """Translate user-facing verification prose; keep URLs/domains unchanged."""
    localized = deepcopy(result)
    localized["translation_available"] = language == "en"
    localized["translation_message"] = None
    if language != "kn":
        return localized

    texts = [localized.get("summary", ""), localized.get("disclaimer", "")]
    slots = [("root", "summary"), ("root", "disclaimer")]
    for index, item in enumerate(localized.get("evidence", [])):
        texts.extend([item.get("title", ""), item.get("excerpt", "")])
        slots.extend([(index, "evidence_title"), (index, "evidence_excerpt")])
    for index, item in enumerate(localized.get("fact_checks", [])):
        texts.append(item.get("review_title", ""))
        slots.append((index, "fact_title"))
    outputs, success, error = translate_texts(texts, "kn")
    for (section, field), value in zip(slots, outputs):
        if section == "root":
            localized[field] = value
        elif field.startswith("evidence_"):
            localized["evidence"][section]["title" if field == "evidence_title" else "excerpt"] = value
        else:
            localized["fact_checks"][section]["review_title"] = value
    localized["translation_available"] = success
    localized["translation_message"] = error
    return localized


def localize_message(message, language="en"):
    if language != "kn" or not message:
        return message, True, None
    translated, success, error = translate_texts([message], "kn")
    return translated[0], success, error
