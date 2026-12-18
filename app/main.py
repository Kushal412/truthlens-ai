import re
from pathlib import Path
from urllib.parse import urlencode

from flask import Blueprint, current_app, jsonify, render_template, request

from app.db import get_history, init_db, save_verification
from app.services.ml_service import predict_language_pattern
from app.services.news_service import fetch_headlines, search_topic
from app.services.ocr_service import extract_text_from_image
from app.services.translation_service import (
    contains_kannada,
    localize_message,
    localize_news_data,
    localize_verification_result,
    translate_texts,
)
from app.services.verifier import verify_claim

main = Blueprint("main", __name__)


def _language(value):
    return "kn" if str(value or "en").lower() in {"kn", "kannada"} else "en"


def _english_input(text):
    """Translate Kannada input to English before intent detection/evidence search."""
    if not contains_kannada(text):
        return text, True, None
    translated, success, error = translate_texts([text], "en", source_language="kn")
    return translated[0], success, error


def _localize_response_message(message, language):
    translated, success, error = localize_message(message, language)
    return translated, success, error


@main.get("/")
def index():
    return render_template("index.html")


@main.get("/api/health")
def health():
    return jsonify({
        "status": "ok",
        "service": "TruthLens AI",
        "nli_enabled": current_app.config.get("ENABLE_NLI", False),
        "ml_classifier_available": Path(current_app.config["ML_MODEL_PATH"]).exists(),
        "factcheck_configured": bool(current_app.config.get("GOOGLE_FACTCHECK_API_KEY")),
        "newsapi_configured": bool(current_app.config.get("NEWSAPI_KEY")),
        "translation_configured": bool(current_app.config.get("GOOGLE_TRANSLATE_API_KEY")),
        "screenshot_ocr": True,
        "kannada_ocr_enabled": bool(current_app.config.get("TESSERACT_KANNADA_ENABLED", True)),
    })


@main.get("/api/news")
def news():
    region = request.args.get("region", "india").lower()
    category = request.args.get("category", "all").lower()
    language = _language(request.args.get("language", "en"))
    try:
        limit = int(request.args.get("limit", 18))
    except ValueError:
        limit = 18
    data = fetch_headlines(region, category, limit, request.args.get("refresh") == "1")
    return jsonify(localize_news_data(data, language))


def _is_news_request(message):
    text = message.lower()
    patterns = (
        r"\b(headlines|top stories|latest news|today.?s news|news today|daily news)\b",
        r"\b(show|get|give|tell me)\b.{0,35}\b(news|headlines)\b",
    )
    return any(re.search(pattern, text) for pattern in patterns)


def _detect_intent(message):
    """Route chat messages before invoking the claim-verification pipeline."""
    text = re.sub(r"\s+", " ", message.lower()).strip()

    topic_about_pattern = r"^(?:latest|recent)\s+(?:news|updates)\s+about\s+|^news\s+about\s+"
    if re.search(topic_about_pattern, text):
        return "topic"
    if _is_news_request(text):
        return "headlines"

    job_pattern = (
        r"\b(hir(?:e|ing)|jobs?|job openings?|vacanc(?:y|ies)|recruit(?:ment|ing)|"
        r"career opportunities|open positions?|placement drives?)\b"
    )
    if re.search(job_pattern, text) or ("company" in text and "job" in text):
        return "jobs"

    if text in {"hi", "hello", "hey", "help", "start"} or "what can you do" in text:
        return "help"

    verification_cues = (
        r"\b(verify|fact.?check|check this claim|is it true|is this true|is this news true|"
        r"real or fake|fake or real|is this fake|is this real|fake news|"
        r"rumou?r|misinformation|viral claim)\b"
    )
    if re.search(verification_cues, text):
        return "verification"

    topic_prefixes = (
        "latest on ", "news about ", "updates on ", "update on ",
        "tell me about ", "what happened to ", "what is happening with ",
        "search for ", "find news about ",
    )
    if text.startswith(topic_prefixes):
        return "topic"

    word_count = len(re.findall(r"\w+", text))
    if word_count <= 5:
        return "topic"
    if "?" not in message and word_count >= 8:
        return "verification"
    return "topic"


def _job_search_links(message):
    text = message.strip()
    remove_phrases = re.compile(
        r"\b(is there|are there|is|are|there|any|company|companies|currently|right now|"
        r"hir(?:e|ing)|job openings?|jobs?|vacanc(?:y|ies)|recruitment|"
        r"career opportunities|open positions?|looking for|find|show me)\b",
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(r"\s+", " ", remove_phrases.sub(" ", text)).strip(" ,.-")
    cleaned = re.sub(r"^(in|at|near)\s+", "", cleaned, flags=re.IGNORECASE)
    query = cleaned or "jobs in India"
    known_location = re.compile(
        r"\b(india|bengaluru|bangalore|mumbai|delhi|hyderabad|pune|chennai|kolkata|noida|gurugram|remote)\b",
        flags=re.IGNORECASE,
    )
    if not known_location.search(query):
        query += " in India"
    return query, [
        {"label": "Google Jobs", "url": "https://www.google.com/search?" + urlencode({"q": query, "ibp": "htl;jobs"})},
        {"label": "LinkedIn Jobs", "url": "https://www.linkedin.com/jobs/search/?" + urlencode({"keywords": query})},
        {"label": "Indeed India", "url": "https://in.indeed.com/jobs?" + urlencode({"q": query})},
    ]


def _perform_verification(claim):
    result = verify_claim(claim)
    result["pattern_signal"] = predict_language_pattern(claim)
    save_verification(claim, result)
    return result


@main.post("/api/verify-image")
def verify_image():
    """Read a news screenshot locally, translate Kannada text if necessary, and check evidence."""
    uploaded = request.files.get("image")
    language = _language(request.form.get("language", "en"))
    if uploaded is None or not uploaded.filename:
        return jsonify({"error": "Please choose a news screenshot to upload."}), 400

    allowed_mime_types = {"image/png", "image/jpeg", "image/webp"}
    allowed_extensions = (".png", ".jpg", ".jpeg", ".webp")
    filename = uploaded.filename.lower()
    if uploaded.mimetype not in allowed_mime_types and not filename.endswith(allowed_extensions):
        return jsonify({"error": "Unsupported image type. Upload a PNG, JPG, or WEBP screenshot."}), 400

    image_bytes = uploaded.read()
    if not image_bytes:
        return jsonify({"error": "The selected image is empty."}), 400
    if len(image_bytes) > 8 * 1024 * 1024:
        return jsonify({"error": "Image is too large. Please upload an image smaller than 8 MB."}), 413

    try:
        extracted_text = extract_text_from_image(image_bytes, language=language)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    except RuntimeError as exc:
        current_app.logger.warning("Screenshot OCR unavailable: %s", exc)
        return jsonify({"error": str(exc)}), 503

    extracted_text = re.sub(r"\n{3,}", "\n\n", extracted_text).strip()
    if len(extracted_text) < 12:
        return jsonify({
            "error": "I couldn't read enough news text from this screenshot. Try a clearer image with the headline and article text visible.",
            "extracted_text": extracted_text,
        }), 422

    english_claim = extracted_text
    if contains_kannada(extracted_text):
        translated, success, error = translate_texts([extracted_text], "en", source_language="kn")
        if not success:
            return jsonify({"error": error or "Kannada-to-English translation is unavailable. Configure GOOGLE_TRANSLATE_API_KEY in .env."}), 503
        english_claim = translated[0]
    english_claim = english_claim[:2500]

    try:
        result = _perform_verification(english_claim)
        result = localize_verification_result(result, language)
        result["extracted_text"] = extracted_text
        if english_claim != extracted_text:
            result["translated_claim"] = english_claim
        result["source_image_name"] = uploaded.filename[:160]
        return jsonify({
            "type": "image_verification",
            "message": result["summary"],
            "translation_available": result.get("translation_available", language == "en"),
            "translation_message": result.get("translation_message"),
            "result": result,
        })
    except Exception as exc:
        current_app.logger.exception("Screenshot verification failed")
        return jsonify({"error": "The screenshot was read, but evidence verification could not be completed. Please try again.", "detail": type(exc).__name__}), 500


@main.post("/api/verify")
def verify():
    payload = request.get_json(silent=True) or {}
    claim = str(payload.get("claim", "")).strip()
    language = _language(payload.get("language", "en"))
    if len(claim) < 12:
        return jsonify({"error": "Please enter a news claim with at least 12 characters."}), 400
    if len(claim) > 2500:
        return jsonify({"error": "Please keep the claim below 2,500 characters."}), 400
    english_claim, translated, error = _english_input(claim)
    if not translated:
        return jsonify({"error": error or "Kannada claim translation is unavailable."}), 503
    try:
        result = _perform_verification(english_claim)
        result = localize_verification_result(result, language)
        result["original_claim"] = claim
        if english_claim != claim:
            result["translated_claim"] = english_claim
        return jsonify(result)
    except Exception as exc:
        current_app.logger.exception("Verification failed")
        return jsonify({"error": "Verification could not be completed. Please try again.", "detail": type(exc).__name__}), 500


@main.post("/api/chat")
def chat():
    payload = request.get_json(silent=True) or {}
    message = str(payload.get("message", "")).strip()
    language = _language(payload.get("language", "en"))
    if not message:
        return jsonify({"error": "Please enter a message."}), 400
    if len(message) > 2500:
        return jsonify({"error": "Please keep your message below 2,500 characters."}), 400

    english_message, translated, translation_error = _english_input(message)
    if not translated:
        return jsonify({"error": translation_error or "Kannada input translation is unavailable."}), 503
    response_language = "kn" if language == "kn" or contains_kannada(message) else language
    intent = _detect_intent(english_message)
    region = str(payload.get("region", "india")).lower()
    if region not in {"india", "world"}:
        region = "india"

    if intent == "headlines":
        category = str(payload.get("category", "all")).lower()
        news_data = localize_news_data(fetch_headlines(region, category, 12, True), response_language)
        message_text, success, error = _localize_response_message(f"Here are the latest {region.title()} headlines I could retrieve.", response_language)
        return jsonify({"type": "news", "message": message_text, "news": news_data,
                        "translation_available": success, "translation_message": error or news_data.get("translation_message")})

    if intent == "jobs":
        query, links = _job_search_links(english_message)
        response_text = (f"I understood that you're looking for hiring information. I don't have a verified job-listings provider connected yet, "
                         f"so I won't invent vacancies. Here are live job searches for: {query}. Open a source to see current listings.")
        response_text, success, error = _localize_response_message(response_text, response_language)
        return jsonify({"type": "jobs", "message": response_text, "links": links,
                        "translation_available": success, "translation_message": error})

    if intent == "topic":
        topic = english_message
        for prefix in ("latest news about ", "recent news about ", "latest updates about ", "news about ",
                       "latest on ", "updates on ", "update on ", "tell me about ", "what happened to ",
                       "what is happening with ", "search for ", "find news about "):
            if topic.lower().startswith(prefix):
                topic = topic[len(prefix):].strip()
                break
        topic_data = localize_news_data(search_topic(topic, region, 12), response_language)
        response_text = f"Here are recent {region.title()} news results I could find about ‘{topic}’. These are news results, not a fact-check verdict."
        response_text, success, error = _localize_response_message(response_text, response_language)
        return jsonify({"type": "topic_news", "message": response_text, "news": topic_data,
                        "translation_available": success, "translation_message": error or topic_data.get("translation_message")})

    if intent == "help":
        response_text = ("I can help in four ways: (1) check a specific news claim for evidence, "
                         "(2) show today's India or World headlines, (3) search recent coverage of a topic such as Bigg Boss, "
                         "and (4) find live job-search pages. You can also upload a news screenshot using the image button. "
                         "For a fact-check, paste the complete claim and ask ‘Is this true?’")
        response_text, success, error = _localize_response_message(response_text, response_language)
        return jsonify({"type": "text", "message": response_text, "translation_available": success, "translation_message": error})

    try:
        result = _perform_verification(english_message)
        result = localize_verification_result(result, response_language)
        result["original_claim"] = message
        if english_message != message:
            result["translated_claim"] = english_message
        response_text = result["summary"]
        return jsonify({"type": "verification", "message": response_text, "result": result,
                        "translation_available": result.get("translation_available", True),
                        "translation_message": result.get("translation_message")})
    except Exception:
        current_app.logger.exception("Chat verification failed")
        return jsonify({"error": "I couldn't complete that check. Please try again."}), 500


@main.get("/api/history")
def history():
    return jsonify({"items": get_history(20)})


@main.app_errorhandler(413)
def request_entity_too_large(_error):
    return jsonify({"error": "Upload is too large. Please choose an image smaller than 8 MB."}), 413


def create_app():
    from flask import Flask
    app = Flask(__name__)
    app.config.from_object("app.config.Config")
    app.config["MAX_CONTENT_LENGTH"] = app.config.get("MAX_CONTENT_LENGTH", 8 * 1024 * 1024)
    app.register_blueprint(main)
    with app.app_context():
        init_db()
    return app
