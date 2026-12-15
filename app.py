
import json
import logging
import sqlite3
import uuid
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path

import numpy as np
from flask import (
    Flask,
    jsonify,
    render_template,
    request,
    send_from_directory,
)
from PIL import Image, UnidentifiedImageError
from werkzeug.exceptions import RequestEntityTooLarge
from werkzeug.utils import secure_filename

BASE_DIR = Path(__file__).resolve().parent
UPLOAD_DIR = BASE_DIR / "uploads"
DATABASE_PATH = BASE_DIR / "oceanguard.db"

UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

ALLOWED_EXTENSIONS = {
    ".jpg", ".jpeg", ".png", ".bmp", ".tiff", ".webp"
}

ALLOWED_IMAGE_FORMATS = {
    "JPEG", "PNG", "BMP", "TIFF", "WEBP"
}

MAX_UPLOAD_SIZE = 16 * 1024 * 1024  # 16 MB


app = Flask(
    __name__,
    template_folder="templates",
    static_folder="static",
)

app.config["UPLOAD_FOLDER"] = str(UPLOAD_DIR)
app.config["MAX_CONTENT_LENGTH"] = MAX_UPLOAD_SIZE

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("oceanguard")


# ---------------------------------------------------------
# 2. POLLUTION CATEGORY PROFILES
# ---------------------------------------------------------

POLLUTION_PROFILES = {
    "uncertain_scene": {
        "label": "Uncertain Scene",
        "algorithm": "Evidence-quality guardrail",
        "recommendations": [
            "Upload a marine or ocean-focused image with visible water or shoreline.",
            "Avoid portraits or images that do not show a marine area.",
            "Use an original, in-focus image without heavy filters.",
            "Obtain field or laboratory evidence before making an environmental claim.",
        ],
    },
    "oil_spills": {
        "label": "Oil Spill",
        "algorithm": "Colour-feature heuristic (oil-spill pattern)",
        "recommendations": [
            "Request expert inspection of the suspected area.",
            "Compare the image with recent satellite imagery.",
            "Notify the relevant marine environmental authority if verified.",
            "Collect water samples for laboratory testing.",
            "Monitor the area for visible changes."
        ],
    },

    "plastic_debris": {
        "label": "Plastic Debris",
        "algorithm": "Colour-variation heuristic",
        "recommendations": [
            "Request field inspection of the suspected debris.",
            "Arrange a documented debris survey.",
            "Record the location and image collection date.",
            "Coordinate safe debris collection with local authorities.",
            "Check the area for repeated debris accumulation."
        ],
    },

    "coral_bleaching": {
        "label": "Coral Bleaching",
        "algorithm": "Brightness and colour heuristic",
        "recommendations": [
            "Request assessment by a marine biologist.",
            "Compare with historical reef images.",
            "Check local sea-surface temperature records.",
            "Inspect the reef for other visible stress indicators.",
            "Avoid disturbing the suspected affected reef."
        ],
    },

    "algal_blooms": {
        "label": "Algal Bloom",
        "algorithm": "Green-colour heuristic",
        "recommendations": [
            "Request water-quality testing.",
            "Check for relevant public-health advisories.",
            "Investigate possible nutrient runoff sources.",
            "Measure dissolved oxygen through field sampling.",
            "Ask specialists to identify the visible bloom."
        ],
    },

    "clear_water": {
        "label": "Clear Water",
        "algorithm": "Blue-dominance heuristic",
        "recommendations": [
            "Continue routine marine monitoring.",
            "Record the image date and collection location.",
            "Compare with previous observations.",
            "Do not treat this result as proof of safe water."
        ],
    },

    "microplastics": {
        "label": "Possible Microplastic Pattern",
        "algorithm": "Image-variation heuristic",
        "recommendations": [
            "Collect water samples for laboratory analysis.",
            "Use microscopy or spectroscopy for confirmation.",
            "Record the sample location and collection conditions.",
            "Compare results with validated sampling methods.",
            "Do not infer microplastic concentration from this image."
        ],
    },
}


# ---------------------------------------------------------
# 3. SQLITE DATABASE
# ---------------------------------------------------------

def get_db_connection():
    """Create a connection to the local SQLite database."""
    connection = sqlite3.connect(DATABASE_PATH)
    connection.row_factory = sqlite3.Row
    return connection


def initialize_database():
    """Create the analysis table if it does not already exist."""
    with get_db_connection() as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS analyses (
                id TEXT PRIMARY KEY,
                filename TEXT NOT NULL,
                original_name TEXT NOT NULL,
                upload_time TEXT NOT NULL,
                pollution_type TEXT NOT NULL,
                pollution_key TEXT NOT NULL,
                pollution_level TEXT NOT NULL,
                confidence REAL NOT NULL,
                affected_area REAL,
                severity_score INTEGER NOT NULL,
                recommendations TEXT NOT NULL,
                quantum_algorithm TEXT NOT NULL,
                processing_time REAL NOT NULL,
                color_analysis TEXT NOT NULL,
                region_analysis TEXT NOT NULL,
                all_scores TEXT NOT NULL,
                status TEXT NOT NULL
            )
            """
        )
        connection.commit()


def save_analysis(record):
    """Save one analysis record in SQLite."""
    with get_db_connection() as connection:
        connection.execute(
            """
            INSERT INTO analyses (
                id, filename, original_name, upload_time,
                pollution_type, pollution_key, pollution_level,
                confidence, affected_area, severity_score,
                recommendations, quantum_algorithm,
                processing_time, color_analysis,
                region_analysis, all_scores, status
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                record["id"],
                record["filename"],
                record["original_name"],
                record["upload_time"],
                record["pollution_type"],
                record["pollution_key"],
                record["pollution_level"],
                record["confidence"],
                record["affected_area"],
                record["severity_score"],
                json.dumps(record["recommendations"]),
                record["quantum_algorithm"],
                record["processing_time"],
                json.dumps(record["color_analysis"]),
                json.dumps(record["region_analysis"]),
                json.dumps(record["all_scores"]),
                record["status"],
            ),
        )
        connection.commit()


def row_to_record(row):
    """Convert a database row into a JSON-friendly dictionary."""
    record = dict(row)

    for field in (
        "recommendations",
        "color_analysis",
        "region_analysis",
        "all_scores",
    ):
        record[field] = json.loads(record[field])

    return record


def get_analysis_by_id(analysis_id):
    with get_db_connection() as connection:
        row = connection.execute(
            "SELECT * FROM analyses WHERE id = ?",
            (analysis_id,),
        ).fetchone()

    return row_to_record(row) if row else None


def get_recent_analyses(limit=50):
    with get_db_connection() as connection:
        rows = connection.execute(
            """
            SELECT * FROM analyses
            ORDER BY upload_time DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()

    return [row_to_record(row) for row in rows]


def get_statistics():
    """Calculate dashboard statistics from saved records."""
    stats = {
        "total_analyses": 0,
        "oil_spills": 0,
        "plastic_debris": 0,
        "coral_bleaching": 0,
        "algal_blooms": 0,
        "clear_water": 0,
        "microplastics": 0,
        "high_severity": 0,
    }

    with get_db_connection() as connection:
        rows = connection.execute(
            """
            SELECT pollution_key, severity_score
            FROM analyses
            """
        ).fetchall()

    stats["total_analyses"] = len(rows)

    for row in rows:
        key = row["pollution_key"]

        if key in stats:
            stats[key] += 1

        if row["severity_score"] >= 70:
            stats["high_severity"] += 1

    return stats


# ---------------------------------------------------------
# 4. IMAGE VALIDATION
# ---------------------------------------------------------

def validate_image(image_bytes, extension):
    """
    Verify that the uploaded bytes contain a supported,
    readable image. Do not trust the filename extension alone.
    """
    if not image_bytes:
        raise ValueError("The uploaded file is empty.")

    if extension.lower() not in ALLOWED_EXTENSIONS:
        raise ValueError("Unsupported image extension.")

    try:
        with Image.open(BytesIO(image_bytes)) as image:
            actual_format = image.format

            if actual_format not in ALLOWED_IMAGE_FORMATS:
                raise ValueError("Unsupported image format.")

            image.verify()

        # Reopen after verify and force image decoding.
        with Image.open(BytesIO(image_bytes)) as image:
            image.load()

            if image.width < 16 or image.height < 16:
                raise ValueError(
                    "Image dimensions are too small. "
                    "Upload an image at least 16 x 16 pixels."
                )

    except (UnidentifiedImageError, OSError) as error:
        raise ValueError("The uploaded file is not a valid image.") from error

    return True


# ---------------------------------------------------------
# 5. IMAGE FEATURE EXTRACTION
# ---------------------------------------------------------

def analyze_image_features(image_bytes):
    """
    Extract basic RGB colour and brightness features.

    These features describe pixels only. They do not identify
    chemical substances or prove environmental contamination.
    """
    with Image.open(BytesIO(image_bytes)) as image:
        image_rgb = image.convert("RGB").resize((256, 256))
        array = np.asarray(image_rgb, dtype=np.float32)

    red = array[:, :, 0]
    green = array[:, :, 1]
    blue = array[:, :, 2]

    skin_mask = (
        (red > 95)
        & (green > 40)
        & (blue > 20)
        & (red > green * 1.15)
        & (red > blue * 1.15)
        & ((red - green) > 15)
    )
    blue_water_mask = (
        (blue > red * 1.12)
        & (blue > green * 1.02)
        & (blue > 70)
    )

    features = {
        "mean_r": float(np.mean(red)),
        "mean_g": float(np.mean(green)),
        "mean_b": float(np.mean(blue)),
        "std_r": float(np.std(red)),
        "std_g": float(np.std(green)),
        "std_b": float(np.std(blue)),
        "brightness": float(np.mean(array)),
        "contrast": float(np.std(array)),
        "blue_dominance": float(np.mean(blue) - np.mean(red)),
        "green_dominance": float(np.mean(green) - np.mean(blue)),
        "dark_ratio": float(np.mean(array < 60)),
        "white_ratio": float(np.mean(array > 200)),
        "skin_ratio": float(np.mean(skin_mask)),
        "blue_water_ratio": float(np.mean(blue_water_mask)),
    }

    return features, array


# ---------------------------------------------------------
# 6. HEURISTIC CLASSIFICATION
# ---------------------------------------------------------

def heuristic_classify(features):
    """
    Calculate category matching scores using image features.

    This is NOT a trained machine-learning model and NOT a
    real quantum algorithm. Scores are evidence-quality heuristics.
    """
    scores = {}

    if features.get("skin_ratio", 0) >= 0.08:
        all_scores = {key: 0.0 for key in POLLUTION_PROFILES}
        all_scores["uncertain_scene"] = 1.0
        return "uncertain_scene", 95.0, all_scores

    scores["oil_spills"] = (
        features["dark_ratio"] * 40
        + max(0, 30 - features["blue_dominance"] * 0.3)
        + (features["contrast"] / 255) * 30
    )

    scores["plastic_debris"] = (
        features["std_r"] * 0.3
        + features["std_g"] * 0.3
        + max(0, 50 - abs(features["brightness"] - 128) * 0.5)
    )

    scores["coral_bleaching"] = (
        features["white_ratio"] * 50
        + max(0, 20 - features["mean_g"] * 0.1)
    )

    scores["algal_blooms"] = (
        max(0, features["green_dominance"]) * 0.6
        + features["mean_g"] * 0.15
    )

    scores["clear_water"] = (
        max(0, features["blue_dominance"]) * 0.7
        + features["mean_b"] * 0.1
        + max(0, features["brightness"] - 100) * 0.2
    )

    scores["microplastics"] = (
        (
            features["std_r"]
            + features["std_g"]
            + features["std_b"]
        ) * 0.2
    )

    ranked = sorted(scores.items(), key=lambda item: item[1], reverse=True)
    best_category = ranked[0][0]
    best_score = ranked[0][1]
    runner_up_score = ranked[1][1]

    evidence_strength = best_score - runner_up_score
    total_variation = (
        features["std_r"]
        + features["std_g"]
        + features["std_b"]
    )

    match_score = 50 + min(45, evidence_strength * 1.8)
    if best_category == "clear_water":
        match_score += min(5, features["blue_water_ratio"] * 5)
    else:
        match_score += min(5, total_variation / 255 * 5)

    match_score = round(max(50, min(99, match_score)), 1)

    remaining_score = max(0.0, (100 - match_score) / (len(scores) - 1))
    normalized = {
        key: (match_score / 100 if key == best_category else remaining_score / 100)
        for key in scores
    }

    return best_category, match_score, normalized


# ---------------------------------------------------------
# 7. 3 x 3 REGION ANALYSIS
# ---------------------------------------------------------

def build_region_analysis(array):
    """
    Divide the image into nine regions and calculate a
    brightness-based visual indicator for each region.
    """
    height, width = array.shape[:2]
    regions = []

    for row in range(3):
        for col in range(3):
            y_start = row * height // 3
            y_end = (row + 1) * height // 3
            x_start = col * width // 3
            x_end = (col + 1) * width // 3

            region = array[y_start:y_end, x_start:x_end]

            brightness = float(np.mean(region))
            contrast = float(np.std(region))

            visual_indicator = int(
                max(
                    0,
                    min(
                        100,
                        100 - brightness * 0.35 + contrast * 0.2,
                    ),
                )
            )

            regions.append(
                {
                    "row": row,
                    "col": col,
                    "brightness": round(brightness, 1),
                    "risk_score": visual_indicator,
                }
            )

    return regions


# ---------------------------------------------------------
# 8. SEVERITY INDICATOR
# ---------------------------------------------------------

def calculate_severity(best_category, match_score, features):
    """
    Produce a visual-priority indicator.

    This is not a measured pollution severity level.
    """
    if best_category == "uncertain_scene":
        score = 0

    elif best_category == "clear_water":
        score = (100 - match_score) * 0.25

    elif best_category == "oil_spills":
        score = (
            match_score * 0.45
            + features["dark_ratio"] * 35
            + (features["contrast"] / 255) * 20
        )

    elif best_category == "plastic_debris":
        variation = (
            features["std_r"]
            + features["std_g"]
            + features["std_b"]
        ) / 255
        score = match_score * 0.45 + variation * 55

    elif best_category == "coral_bleaching":
        score = (
            match_score * 0.45
            + features["white_ratio"] * 35
            + features["brightness"] / 255 * 20
        )

    elif best_category == "algal_blooms":
        green_ratio = min(1.0, max(0.0, features["mean_g"] / 255))
        green_dominance = min(1.0, max(0.0, features["green_dominance"] / 255))
        score = match_score * 0.45 + green_ratio * 30 + green_dominance * 25

    elif best_category == "microplastics":
        variation = (
            features["std_r"]
            + features["std_g"]
            + features["std_b"]
        ) / 255
        score = (
            match_score * 0.45
            + variation * 35
            + (features["contrast"] / 255) * 20
        )

    else:
        score = match_score * 0.5

    score = int(max(0, min(100, round(score))))

    if score < 30:
        level = "Low"
    elif score < 60:
        level = "Moderate"
    elif score < 80:
        level = "High"
    else:
        level = "Critical"

    return score, level


# ---------------------------------------------------------
# 9. WEB ROUTES
# ---------------------------------------------------------

@app.route("/", methods=["GET"])
def index():
    """Load the frontend page."""
    return render_template("index.html")


@app.route("/health", methods=["GET"])
def health():
    """Simple backend health check."""
    return jsonify(
        {
            "status": "ok",
            "application": "OceanGuard AI",
            "database": "SQLite",
        }
    )


@app.route("/api/analyze", methods=["POST"])
def analyze():
    """Validate and analyse an uploaded marine image."""
    if "image" not in request.files:
        return jsonify({"error": "No image file provided."}), 400

    uploaded_file = request.files["image"]

    if not uploaded_file or uploaded_file.filename == "":
        return jsonify({"error": "No image selected."}), 400

    original_name = secure_filename(uploaded_file.filename)

    if not original_name:
        return jsonify({"error": "Invalid filename."}), 400

    extension = Path(original_name).suffix.lower()

    if extension not in ALLOWED_EXTENSIONS:
        return jsonify(
            {
                "error": (
                    "Unsupported file type. "
                    "Use JPG, JPEG, PNG, BMP, TIFF or WEBP."
                )
            }
        ), 400

    image_bytes = uploaded_file.read(MAX_UPLOAD_SIZE + 1)

    if len(image_bytes) > MAX_UPLOAD_SIZE:
        return jsonify({"error": "Image exceeds the 16 MB limit."}), 413

    try:
        validate_image(image_bytes, extension)
    except ValueError as error:
        return jsonify({"error": str(error)}), 400

    import time

    start_time = time.perf_counter()
    analysis_id = str(uuid.uuid4())
    stored_filename = f"{analysis_id}{extension}"
    save_path = UPLOAD_DIR / stored_filename

    try:
        # Extract image features.
        features, image_array = analyze_image_features(image_bytes)

        # Classify using transparent heuristic rules.
        category, match_score, all_scores = heuristic_classify(features)
        profile = POLLUTION_PROFILES[category]

        # Calculate visual-priority indicator.
        severity_score, severity_level = calculate_severity(
            category,
            match_score,
            features,
        )

        # Create region analysis.
        region_analysis = build_region_analysis(image_array)

        processing_time = round(
            time.perf_counter() - start_time,
            4,
        )

        # Save only after successful analysis.
        save_path.write_bytes(image_bytes)

        record = {
            "id": analysis_id,
            "filename": stored_filename,
            "original_name": original_name,
            "upload_time": datetime.now(timezone.utc).isoformat(),
            "pollution_type": profile["label"],
            "pollution_key": category,
            "pollution_level": severity_level,

            # This is a heuristic match score, not a probability.
            "confidence": match_score,
            "screening_confidence": match_score,

            # No geographic scale is available from this image.
            "affected_area": None,

            "severity_score": severity_score,
            "recommendations": profile["recommendations"],
            "quantum_algorithm": profile["algorithm"],
            "processing_time": processing_time,

            "color_analysis": {
                "mean_rgb": [
                    round(features["mean_r"], 1),
                    round(features["mean_g"], 1),
                    round(features["mean_b"], 1),
                ],
                "brightness": round(features["brightness"], 1),
                "contrast": round(features["contrast"], 1),
            },

            "region_analysis": region_analysis,

            "all_scores": {
                POLLUTION_PROFILES[key]["label"]: round(value * 100, 1)
                for key, value in all_scores.items()
            },

            "status": "completed",

            "analysis_notice": (
                "Heuristic image screening only. "
                "This result does not confirm pollution. "
                "Expert and laboratory verification may be required."
            ),
        }

        save_analysis(record)

        record["image_url"] = f"/uploads/{stored_filename}"

        return jsonify(record), 200

    except Exception:
        logger.exception("Image analysis failed.")

        # Remove an uploaded image if saving or database work failed.
        if save_path.exists():
            try:
                save_path.unlink()
            except OSError:
                logger.exception("Could not remove failed upload.")

        return jsonify(
            {
                "error": (
                    "Image analysis failed. Check the server terminal "
                    "for the technical error."
                )
            }
        ), 500


@app.route("/api/history", methods=["GET"])
def history():
    """Return the latest 50 saved analyses."""
    return jsonify(get_recent_analyses(limit=50))


@app.route("/api/analysis/<analysis_id>", methods=["GET"])
def get_analysis(analysis_id):
    """Return one analysis by its ID."""
    record = get_analysis_by_id(analysis_id)

    if record is None:
        return jsonify({"error": "Analysis not found."}), 404

    record["image_url"] = f"/uploads/{record['filename']}"
    return jsonify(record)


@app.route("/api/stats", methods=["GET"])
def stats():
    """Return dashboard statistics."""
    return jsonify(get_statistics())


@app.route("/uploads/<path:filename>", methods=["GET"])
def uploaded_file(filename):
    """Serve an image stored in the uploads directory."""
    return send_from_directory(
        app.config["UPLOAD_FOLDER"],
        filename,
        as_attachment=False,
    )


# ---------------------------------------------------------
# 10. ERROR HANDLERS
# ---------------------------------------------------------

@app.errorhandler(RequestEntityTooLarge)
def handle_large_file(error):
    return jsonify(
        {"error": "Upload too large. Maximum allowed size is 16 MB."}
    ), 413
@app.errorhandler(404)
def handle_not_found(error):
    if request.path.startswith("/api/"):
        return jsonify({"error": "API endpoint not found."}), 404

    return "Page not found.", 404


# ---------------------------------------------------------
# 11. START APPLICATION
# ---------------------------------------------------------

initialize_database()


if __name__ == "__main__":
    # Local-only development server. Debug mode stays disabled.
    app.run(
        host="127.0.0.1",
        port=5000,
        debug=False,
    )