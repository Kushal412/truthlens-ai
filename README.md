# TruthLens AI

**TruthLens AI** is a Flask-based news verification assistant and India + World headline dashboard. It combines live news discovery, optional Google Fact Check Tools lookups, optional Natural Language Inference (NLI), and an optional dataset-trained text-pattern classifier.

> **Important:** No model can prove a story true from wording alone. TruthLens keeps an `unverified` result when evidence is insufficient. Its ML classifier is a secondary language-pattern signal and never controls the final verdict.

## 1. Features

- Responsive dark dashboard built with HTML, CSS and vanilla JavaScript.
- Screenshot upload (PNG/JPG/WEBP) with local Tesseract OCR and evidence verification.
- English/Kannada news display and assistant explanations when Google Cloud Translation is configured.
- Intent-aware chat interface for claim verification, daily headlines, topic news searches, job-search links, and help.
- India and World headline feeds with category filters.
- News retrieval using optional NewsAPI, GDELT DOC search (rolling 24-hour window for the headline panel), and RSS fallback feeds.
- Optional Google Fact Check Tools API lookup for previously reviewed claims.
- Optional DeBERTa NLI model to compare retrieved article text with the submitted claim.
- Optional TF-IDF + Logistic Regression classifier trained from a labelled CSV.
- SQLite verification history.
- Evidence links, source names, publication metadata where supplied, and an uncertainty-aware result.

## 2. Architecture

```text
Browser (HTML / CSS / JavaScript)
             |
       Flask REST API
      /      |       \
   Chat     News     Verify
            |          |
       GDELT / RSS     +--------------------+
       / NewsAPI       |                    |
                 Google Fact Check      Article search
                 Tools API (optional)   + text extraction
                                            |
                                      DeBERTa NLI (optional)
                                            |
                                    Evidence aggregation
                                            |
                                  credible / contradicted /
                                     mixed / unverified
                                            |
                                     SQLite history

Optional secondary signal: TF-IDF + Logistic Regression classifier
```

### Verdict policy

- **Supported by evidence:** a close fact-check review supports the claim, or multiple independent article domains produce strong NLI entailment evidence.
- **Contradicted:** a close fact-check review contradicts the claim, or multiple independent domains produce strong NLI contradiction evidence.
- **Mixed evidence:** credible evidence points in different directions.
- **Unverified:** no close fact-check or sufficient independent evidence is available.

The displayed evidence-strength percentage is a conservative engineering heuristic, not a calibrated probability of truth. The ML classifier score is also not a calibrated truth probability. Review original sources, dates, geography, and context.

## 3. Requirements

- Python 3.10 or newer recommended.
- Internet connection for live news and fact-check searches.
- Optional API keys described below.
- Optional extra disk space and RAM for the transformer model. The first NLI-enabled run downloads model weights from Hugging Face.

## 4. Run locally on Windows

Open Command Prompt or PowerShell in the project folder.

```powershell
# 1. Create a virtual environment
py -m venv .venv

# 2. Activate it (PowerShell)
.\.venv\Scripts\Activate.ps1

# 3. Install the normal app dependencies
python -m pip install --upgrade pip
pip install -r requirements.txt

# 4. Create your local environment file
Copy-Item .env.example .env

# 5. Run the app
python run.py
```

Open **http://127.0.0.1:5000** in your browser.

Command Prompt activation instead:

```bat
.venv\Scripts\activate
copy .env.example .env
```

On macOS / Linux:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
python run.py
```

## 5. Enable real-time evidence analysis

The base application runs without API keys. For more complete verification, configure optional services in `.env`.

### Google Fact Check Tools API

1. Create or select a project in Google Cloud Console.
2. Enable the Fact Check Tools API.
3. Create an API key and set it as `GOOGLE_FACTCHECK_API_KEY` in `.env`.
4. Restart Flask.

The app searches the `claims:search` endpoint and only treats a result as a direct match when the submitted claim is sufficiently similar to the reviewed claim text. Related reviews are shown as references, not treated as proof.

Documentation: https://developers.google.com/fact-check/tools/api/reference/rest/v1alpha1/claims/search

### DeBERTa NLI model (advanced)

Install the optional transformer dependencies:

```powershell
pip install -r requirements-ml.txt
```

Then set these values in `.env`:

```env
ENABLE_NLI=true
NLI_MODEL_NAME=cross-encoder/nli-deberta-v3-base
```

Restart the application. The first model load may take several minutes and needs an internet connection. A CPU works but inference may be slow; a supported GPU can make it faster.

The NLI model compares article text (premise) with the user claim (hypothesis) and estimates entailment, contradiction, or neutral. NLI scores are not a substitute for human fact-checking. Article sites can block automated extraction, and search coverage is incomplete.

Model card: https://huggingface.co/cross-encoder/nli-deberta-v3-base

### NewsAPI (optional headlines provider)

Set `NEWSAPI_KEY` in `.env` to enable an additional provider. The app falls back to GDELT and selected RSS feeds if NewsAPI is not configured or unavailable. Review the provider's current plan, terms, and rate limits before using it in a public deployment.

NewsAPI: https://newsapi.org/
GDELT DOC API: https://blog.gdeltproject.org/gdelt-doc-2-0-api-debuts/

## 6. Train the optional ML text-pattern classifier

The repository does not ship a fake/real dataset. Obtain a legally usable labelled dataset and save it as a CSV with two columns:

- `text`: the news article or claim text.
- `label`: `fake` / `real` (also accepts `false` / `true`, `0` / `1`).

Example command:

```powershell
python scripts/train_model.py data/fake_news.csv
```

For different column names:

```powershell
python scripts/train_model.py data/dataset.csv --text-column article --label-column class
```

The script creates `models/fake_news_pipeline.joblib` and prints a held-out classification report. Keep the train/test data source and split methodology with your project report. Dataset benchmark performance is not real-world fact-checking accuracy. Do not train or evaluate on synthetic labels and present the result as real-world reliability.

## 7. API endpoints

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/` | Web dashboard |
| GET | `/api/health` | Check enabled services |
| GET | `/api/news?region=india&category=all` | Fetch headlines |
| POST | `/api/verify` | Verify a submitted claim |
| POST | `/api/chat` | Route chat to headlines, topic search, job-search links, help, or claim verification |
| GET | `/api/history` | Retrieve recent verification history |

Example verification request:

```bash
curl -X POST http://127.0.0.1:5000/api/verify \
  -H "Content-Type: application/json" \
  -d '{"claim":"Paste a complete news claim here."}'
```

## 8. Project structure

```text
truthlens-ai/
├── app/
│   ├── main.py                 # Flask routes and app factory
│   ├── config.py               # Environment configuration
│   ├── db.py                   # SQLite history storage
│   ├── services/
│   │   ├── news_service.py     # NewsAPI, GDELT and RSS providers
│   │   ├── verifier.py         # Fact-check, article retrieval and NLI
│   │   ├── ml_service.py       # Optional ML text-pattern model
│   │   ├── ocr_service.py      # Local screenshot OCR (English/Kannada)
│   │   └── translation_service.py # Optional Google Cloud Translation
│   ├── templates/index.html    # Dashboard
│   └── static/
│       ├── css/styles.css
│       └── js/app.js
├── scripts/train_model.py      # Train optional TF-IDF classifier
├── data/                       # Put your dataset here
├── models/                     # Trained model output
├── instance/                   # SQLite database created at runtime
├── .env.example
├── requirements.txt
├── requirements-ml.txt
└── run.py
```

## 9. Limitations and responsible use

- Search engines, RSS feeds, and article sites can be unavailable, delayed, incomplete, or rate-limited.
- A news story may be developing; an absence of corroboration is not proof that it is false.
- A trusted publisher can make mistakes, and multiple outlets can repeat the same original report. Distinct domains do not guarantee independent reporting.
- Fact-check ratings are publisher-authored and may be specific to a date or wording. Read the original review.
- NLI can misread numbers, dates, negation, sarcasm, context, and nuanced claims.
- This starter is intended for learning and demonstration. Before public deployment, add authentication, rate limiting, CSRF protection for state-changing browser flows, HTTPS, stronger URL-fetch protections, background jobs, database migrations, logging, tests, and human review for high-impact claims.

## 10. Next recommended improvements

1. Add unit tests and a labelled, locally relevant validation set.
2. Store provider, timestamps, model versions, and evidence snapshots for reproducibility.
3. Evaluate Kannada-to-English translated claims against a manually reviewed Kannada test set.
4. Add claim extraction for long articles and claim-by-claim evidence mapping.
5. Add a human-review workflow for politics, health, emergencies, and other high-impact topics.

## 11. Upload a news screenshot for verification

The chat box now has a **Check screenshot** button. It accepts PNG, JPG/JPEG, and WEBP images up to 8 MB. TruthLens uses local Tesseract OCR to extract the headline/article text, then submits the extracted claim to the evidence-verification service. The uploaded image is processed in memory and is not saved to the project folder.

### Install Tesseract on Windows

1. Install the 64-bit Tesseract OCR engine using the Windows installer linked from the official Tesseract installation guide: https://tesseract-ocr.github.io/tessdoc/Installation.html
2. During installation, include English language data.
3. Download `kan.traineddata` from the Tesseract language-data repository: https://github.com/tesseract-ocr/tessdata_best/raw/main/kan.traineddata
4. Copy `kan.traineddata` into the Tesseract `tessdata` folder, typically `C:\Program Files\Tesseract-OCR\tessdata`.
5. Ensure `.env` contains the correct executable path, for example:

```env
TESSERACT_CMD=C:/Program Files/Tesseract-OCR/tesseract.exe
TESSERACT_KANNADA_ENABLED=true
```

Restart the Flask server after installing language data. For Kannada screenshot OCR, both `eng` and `kan` language data must be available. If Tesseract is installed elsewhere, change `TESSERACT_CMD` to its actual path.

## 12. Show headlines and assistant explanations in Kannada

The dashboard language selector offers **English** and **ಕನ್ನಡ · Kannada**. The English feed remains the original source text. Kannada mode translates headline titles, summaries, chat replies, and verification explanations while preserving original publisher links.

Kannada translation uses Google Cloud Translation Basic v2. It is optional and requires a Google Cloud project, the Cloud Translation API enabled, an API key, and billing/quota enabled as required by Google's current account setup.

1. Set up Cloud Translation Basic: https://docs.cloud.google.com/translate/docs/setup
2. Create an API key restricted to the Cloud Translation API.
3. Put the key in your local `.env` file:

```env
GOOGLE_TRANSLATE_API_KEY=your_google_cloud_translation_api_key
```

4. Restart Flask and choose `ಕನ್ನಡ · Kannada` in the top-right language selector.

The API key is read only by Flask and is never sent to the browser. If no key is configured or the provider is unavailable, TruthLens keeps the original text and displays a warning instead of pretending the English content was translated. Google Cloud Translation can incur usage charges; review current pricing and quotas before enabling it.

Kannada user-entered questions and screenshot text are translated into English before news search/fact-check retrieval, because the current search/evidence pipeline is English-oriented. The original extracted screenshot text is retained in the verification result for comparison. Translation may alter names, dates, numbers, and meaning; verify the original source manually.

## 13. Updated endpoints

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/api/news?region=india&language=kn` | Fetch and optionally translate headlines |
| POST | `/api/verify-image` | Upload a screenshot as multipart form data (`image`, optional `language`) |
| POST | `/api/chat` | Chat with optional `language: "en"` or `"kn"` |
| GET | `/api/health` | Includes translation and OCR configuration status |

The screenshot endpoint requires the local Tesseract executable and language data. Kannada language output requires a configured Google Cloud Translation key. Kannada OCR requires `kan.traineddata`.
