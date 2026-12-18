"""Local OCR for news screenshots using the installed Tesseract engine."""

from io import BytesIO
import re

from flask import current_app
from PIL import Image, ImageEnhance, ImageFilter, ImageOps


def extract_text_from_image(image_bytes, language="en"):
    """Extract English or mixed English/Kannada text from an uploaded image.

    The image is processed locally. Kannada screenshots need Tesseract's
    `kan.traineddata` language file in its tessdata directory.
    """
    try:
        import pytesseract
    except ImportError as exc:
        raise RuntimeError(
            "OCR Python packages are missing. Run: python -m pip install -r requirements.txt"
        ) from exc

    configured_binary = current_app.config.get("TESSERACT_CMD", "").strip()
    if configured_binary:
        pytesseract.pytesseract.tesseract_cmd = configured_binary

    try:
        with Image.open(BytesIO(image_bytes)) as original:
            image = ImageOps.exif_transpose(original).convert("RGB")
    except Exception as exc:
        raise ValueError("The uploaded file is not a readable image. Please upload a PNG, JPG, or WEBP screenshot.") from exc

    max_dimension = 2600
    if max(image.size) > max_dimension:
        ratio = max_dimension / max(image.size)
        image = image.resize((int(image.width * ratio), int(image.height * ratio)))
    image = ImageOps.grayscale(image)
    image = ImageEnhance.Contrast(image).enhance(1.5)
    image = image.filter(ImageFilter.SHARPEN)

    ocr_language = "eng"
    if language == "kn" and current_app.config.get("TESSERACT_KANNADA_ENABLED", True):
        ocr_language = "eng+kan"

    try:
        available = pytesseract.get_languages(config="")
        missing = [part for part in ocr_language.split("+") if part not in available]
        if missing:
            if "kan" in missing:
                raise RuntimeError(
                    "Kannada screenshot reading is not installed yet. Add kan.traineddata to Tesseract's tessdata folder, "
                    "then restart TruthLens. See the README section 'Kannada screenshot OCR'."
                )
            raise RuntimeError("Tesseract English language data is missing. Reinstall Tesseract with English language data.")
        text = pytesseract.image_to_string(image, lang=ocr_language, config="--oem 3 --psm 6")
    except pytesseract.pytesseract.TesseractNotFoundError as exc:
        raise RuntimeError(
            "Tesseract OCR is not installed or Windows cannot find it. Install Tesseract and set TESSERACT_CMD in .env."
        ) from exc
    except RuntimeError:
        raise
    except Exception as exc:
        raise RuntimeError(f"OCR could not read this image ({type(exc).__name__}).") from exc

    lines = [re.sub(r"\s+", " ", line).strip() for line in text.splitlines()]
    return "\n".join(line for line in lines if line)[:6000].strip()
