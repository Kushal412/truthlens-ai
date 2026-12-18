"""Train the optional fake/real text-pattern classifier.

Expected CSV columns: text,label. Labels must identify real/true and fake/false.
The classifier is a secondary signal only; it must never determine the app verdict.
"""
import argparse
from pathlib import Path
import sys

import joblib
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import classification_report, confusion_matrix
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline

BASE_DIR = Path(__file__).resolve().parents[1]


def normalize_label(value):
    label = str(value).strip().lower()
    if label in {"fake", "false", "0", "unreliable"}:
        return "fake"
    if label in {"real", "true", "1", "reliable"}:
        return "real"
    return None


def main():
    parser = argparse.ArgumentParser(description="Train TruthLens text-pattern classifier")
    parser.add_argument("csv", help="Path to labelled CSV file")
    parser.add_argument("--text-column", default="text")
    parser.add_argument("--label-column", default="label")
    args = parser.parse_args()

    frame = pd.read_csv(args.csv)
    missing = {args.text_column, args.label_column} - set(frame.columns)
    if missing:
        sys.exit(f"Missing CSV columns: {', '.join(sorted(missing))}")
    frame = frame[[args.text_column, args.label_column]].dropna().copy()
    frame["label_normalized"] = frame[args.label_column].map(normalize_label)
    frame[args.text_column] = frame[args.text_column].astype(str).str.strip()
    frame = frame[(frame["label_normalized"].notna()) & (frame[args.text_column].str.len() >= 20)]
    if frame["label_normalized"].nunique() != 2 or len(frame) < 100:
        sys.exit("Need at least 100 usable rows and both real and fake labels.")

    X_train, X_test, y_train, y_test = train_test_split(
        frame[args.text_column], frame["label_normalized"], test_size=0.2,
        random_state=42, stratify=frame["label_normalized"],
    )
    pipeline = Pipeline([
        ("tfidf", TfidfVectorizer(max_features=50000, ngram_range=(1, 2), min_df=2, stop_words="english", strip_accents="unicode")),
        ("classifier", LogisticRegression(max_iter=1200, class_weight="balanced")),
    ])
    pipeline.fit(X_train, y_train)
    predictions = pipeline.predict(X_test)
    print("Hold-out evaluation (dataset benchmark, not real-world truth accuracy):")
    print(classification_report(y_test, predictions, zero_division=0))
    print("Confusion matrix [fake, real]:")
    print(confusion_matrix(y_test, predictions, labels=["fake", "real"]))

    output = BASE_DIR / "models" / "fake_news_pipeline.joblib"
    output.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(pipeline, output)
    print(f"Saved model to: {output}")
    print("Reminder: this model detects dataset-learned text patterns. It does not establish whether a live claim is true.")


if __name__ == "__main__":
    main()
