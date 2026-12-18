from pathlib import Path
import joblib
from flask import current_app

_cached_model = None
_cached_path = None


def _load_model():
    global _cached_model, _cached_path
    path = Path(current_app.config["ML_MODEL_PATH"])
    if not path.exists():
        return None
    if _cached_model is None or _cached_path != str(path):
        _cached_model = joblib.load(path)
        _cached_path = str(path)
    return _cached_model


def predict_language_pattern(text):
    """Return an optional dataset-trained language-pattern signal, never a truth verdict."""
    model = _load_model()
    if model is None:
        return {
            "available": False,
            "label": None,
            "confidence": None,
            "note": "No trained classifier found. Follow README.md to train one with a labelled dataset.",
        }
    probabilities = model.predict_proba([text])[0]
    classes = list(model.classes_)
    best_index = int(probabilities.argmax())
    label = str(classes[best_index]).lower()
    return {
        "available": True,
        "label": label,
        "confidence": round(float(probabilities[best_index]), 3),
        "note": "This is a text-pattern signal learned from the training dataset, not evidence that the claim is true or false.",
    }
