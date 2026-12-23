import os
import re
import secrets
import shutil
import sqlite3
import time
import hashlib
import unicodedata
import uuid
import datetime
import json
import urllib.request
import urllib.error
from contextlib import contextmanager
from functools import lru_cache, wraps
from pathlib import Path
from threading import Lock
from urllib.parse import (
    parse_qs,
    quote,
    urlencode,
    urlsplit,
    urlunsplit,
)

import cv2
import mediapipe as mp
import numpy as np
from flask import (
    Flask,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    Response,
    send_from_directory,
    session,
    url_for,
)
from flask_limiter import Limiter
from flask_limiter.errors import RateLimitExceeded
from flask_limiter.util import get_remote_address
from werkzeug.security import check_password_hash, generate_password_hash

from config import (
    HAND_DETECTION_CONFIDENCE,
    MODEL_CONFIDENCE,
    MODEL_NAME,
)
from utils.feature_extraction import (
    FEATURE_COUNT,
    extract_face_result,
    extract_features,
    extract_hand_result,
)
from utils.model import ASLClassificationModel
from utils.news import load_daily_news
from utils.sentence_translation import SentenceTranslator
from utils.strings import ExpressionHandler
from utils.temporal_model import TemporalClassificationModel
from utils.video_promotion import build_known_class_choices, promote_video_file


BASE_DIR = Path(__file__).resolve().parent
if os.environ.get("VERCEL"):
    DATABASE_PATH = Path("/tmp") / "signtalk-users.sqlite3"
else:
    DATABASE_PATH = BASE_DIR / "data" / "users.sqlite3"
DATABASE_PATH = Path(
    os.environ.get("SIGNTALK_DATABASE_PATH", str(DATABASE_PATH))
).expanduser()


def load_or_create_secret_key():
    """Return SIGNTALK_SECRET_KEY or persist a local key beside the database."""
    configured = os.environ.get("SIGNTALK_SECRET_KEY", "").strip()
    if configured:
        return configured

    secret_path = Path(
        os.environ.get("SIGNTALK_SECRET_KEY_PATH", str(DATABASE_PATH.parent / ".secret_key"))
    ).expanduser()
    try:
        if secret_path.is_file():
            stored = secret_path.read_text(encoding="utf-8").strip()
            if stored:
                return stored
        secret_path.parent.mkdir(parents=True, exist_ok=True)
        generated = secrets.token_hex(32)
        secret_path.write_text(generated, encoding="utf-8")
        try:
            os.chmod(secret_path, 0o600)
        except OSError:
            pass
        return generated
    except OSError:
        return secrets.token_hex(32)


def get_rate_limit_key():
    forwarded_for = request.headers.get("X-Forwarded-For", "")
    client_ip = (
        request.headers.get("CF-Connecting-IP", "").strip()
        or (forwarded_for.split(",")[0].strip() if forwarded_for else "")
        or get_remote_address()
    )
    if "user_id" in session:
        return f"user:{session['user_id']}:{client_ip}"
    return f"ip:{client_ip}"


app = Flask(__name__)
app.secret_key = load_or_create_secret_key()
app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=(
        os.environ.get("SIGNTALK_COOKIE_SECURE") == "1"
        or bool(os.environ.get("VERCEL"))
    ),
)
app.config["MAX_CONTENT_LENGTH"] = 50 * 1024 * 1024
limiter = Limiter(
    key_func=get_rate_limit_key,
    app=app,
    storage_uri="memory://",
    enabled=os.environ.get("SIGNTALK_DISABLE_RATE_LIMIT") != "1",
)
DATA_DIRECTORY = BASE_DIR / "data"
AUDIO_DIRECTORY = BASE_DIR / "audio"
VIDEO_SAMPLE_DIRECTORY = BASE_DIR / "Video_mau"
VIDEO_TRAIN_DIRECTORY = BASE_DIR / "Videos_Train"
VIDEO_TEMP_DIRECTORY = BASE_DIR / "Video_temp"
VIDEO_UPDATE_DIRECTORY = BASE_DIR / "Video_update"
VIDEO_REJECTED_DIRECTORY = BASE_DIR / "Video_rejected"
CONTRIBUTION_MAX_SIZE = 50 * 1024 * 1024
CONTRIBUTION_MIN_DURATION = 1.0
CONTRIBUTION_MAX_DURATION = 60.0
CONTRIBUTION_MIN_WIDTH = 320
CONTRIBUTION_MIN_HEIGHT = 240
PARALLEL_CORPUS_DIRECTORY = BASE_DIR / "Parallel-Corpus-Vie-VSL-main"
_temporal_model_override = os.environ.get("SIGNTALK_TEMPORAL_MODEL_PATH", "").strip()
TEMPORAL_MODEL_PATH = (
    Path(_temporal_model_override)
    if os.path.isabs(_temporal_model_override)
    else BASE_DIR / _temporal_model_override
) if _temporal_model_override else BASE_DIR / "models" / "vsl_temporal_model.pkl"
AUDIO_EXTENSIONS = {".mp3", ".m4a", ".ogg", ".wav"}
VIDEO_EXTENSIONS = {".mp4", ".m4v", ".mov", ".webm"}
DATA_EXTENSIONS = {".npy"}
LEGACY_VIETQR_SETTINGS = {
    "vietqr_bank_id": os.environ.get("SIGNTALK_VIETQR_BANK_ID", "").strip(),
    "vietqr_account_no": os.environ.get("SIGNTALK_VIETQR_ACCOUNT_NO", "").strip(),
    "vietqr_account_name": os.environ.get("SIGNTALK_VIETQR_ACCOUNT_NAME", "").strip(),
}
DEFAULT_SYSTEM_SETTINGS = {
    "active_model": "2",
    "vietqr_bank_id": "",
    "vietqr_account_no": "",
    "vietqr_account_name": "",
    "chatbot_api_key": "",
    "chatbot_api_url": "https://api.openai.com/v1/chat/completions",
    "chatbot_model": "gpt-4o-mini",
}
TRACKED_PAGE_ENDPOINTS = {
    "index",
    "guide",
    "reviews",
    "contribute",
    "share_signs",
    "login",
    "register",
}
VISIT_STATS_WINDOWS = {
    "day": 24 * 60 * 60,
    "week": 7 * 24 * 60 * 60,
    "month": 30 * 24 * 60 * 60,
}


def normalize_label(label):
    return unicodedata.normalize("NFC", label).casefold()


def normalize_catalog_label(label):
    decomposed = unicodedata.normalize("NFD", str(label))
    without_marks = "".join(
        character
        for character in decomposed
        if not unicodedata.combining(character)
    )
    return re.sub(r"[^a-z0-9]", "", without_marks.casefold())


def count_vocabulary_files():
    if not DATA_DIRECTORY.is_dir():
        return 0
    return sum(
        1
        for path in DATA_DIRECTORY.iterdir()
        if (
            path.is_file()
            and path.suffix.lower() in DATA_EXTENSIONS
            and normalize_label(path.stem) != normalize_label("bình_thường")
        )
    )


AUDIO_FILES_BY_LABEL = {
    normalize_label(path.stem): path.name
    for path in AUDIO_DIRECTORY.iterdir()
    if path.is_file() and path.suffix.lower() in AUDIO_EXTENSIONS
} if AUDIO_DIRECTORY.is_dir() else {}


@contextmanager
def get_db_connection():
    connection = sqlite3.connect(DATABASE_PATH)
    connection.row_factory = sqlite3.Row
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def validate_contribution_video(path, uploaded_size):
    if uploaded_size > CONTRIBUTION_MAX_SIZE:
        return None, "Dung lượng video vượt quá giới hạn 50 MB."
    if not path.is_file() or path.stat().st_size == 0:
        return None, "Tệp video rỗng hoặc không thể đọc."

    capture = cv2.VideoCapture(str(path))
    if not capture.isOpened():
        capture.release()
        return None, "Định dạng video không hợp lệ hoặc tệp video bị lỗi."

    frame_count = int(capture.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    fps = float(capture.get(cv2.CAP_PROP_FPS) or 0)
    width = int(capture.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
    height = int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
    duration = frame_count / fps if fps > 0 else 0.0
    try:
        codec_value = int(capture.get(cv2.CAP_PROP_FOURCC))
        codec = "".join(
            chr((codec_value >> (8 * part)) & 0xFF)
            for part in range(4)
        ).strip("\x00 ")
    except (AttributeError, ValueError, OverflowError):
        codec = ""
    if duration <= 0 and frame_count > 0:
        duration = float(frame_count) / 30.0

    if duration < CONTRIBUTION_MIN_DURATION:
        capture.release()
        return None, "Thời lượng video quá ngắn; video cần dài ít nhất 1 giây."
    if duration > CONTRIBUTION_MAX_DURATION:
        capture.release()
        return None, "Thời lượng video vượt quá giới hạn cho phép là 60 giây."
    if width < CONTRIBUTION_MIN_WIDTH or height < CONTRIBUTION_MIN_HEIGHT:
        capture.release()
        return None, "Độ phân giải video tối thiểu là 320 x 240 pixel."

    sampled_frames = []
    sample_indexes = {
        0,
        max(frame_count // 2, 0),
        max(frame_count - 1, 0),
    }
    index = 0
    while len(sampled_frames) < 3:
        success, frame = capture.read()
        if not success:
            break
        if index in sample_indexes:
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            if gray.size:
                sampled_frames.append(gray)
        index += 1
    capture.release()

    if not sampled_frames:
        return None, "Video không có hình ảnh có thể phát."
    has_visible_content = any(
        float(frame.std()) >= 2.0 and float(frame.mean()) > 0.0
        for frame in sampled_frames
    )
    if not has_visible_content:
        return None, "Video có thể trống hoặc không chứa hình ảnh rõ ràng."

    return {
        "duration_seconds": round(duration, 2),
        "width": width,
        "height": height,
        "frame_count": frame_count,
        "codec": codec,
    }, None


def build_video_catalog():
    display_labels = {
        normalize_catalog_label(label): display_label
        for label, display_label in ExpressionHandler.MAPPING.items()
    }
    folders = {}
    if VIDEO_SAMPLE_DIRECTORY.is_dir():
        folders = {
            normalize_catalog_label(path.name): path
            for path in VIDEO_SAMPLE_DIRECTORY.iterdir()
            if path.is_dir()
        }

    vocabulary = {
        folder_key: folder.name
        for folder_key, folder in folders.items()
    }

    catalog = []
    for label_key, label in sorted(
        vocabulary.items(),
        key=lambda item: display_labels.get(item[0], item[1]).casefold(),
    ):
        folder = folders.get(label_key)
        videos = sorted(
            (
                path
                for path in folder.iterdir()
                if path.is_file() and path.suffix.lower() in VIDEO_EXTENSIONS
            ) if folder else [],
            key=lambda path: path.name.casefold(),
        )
        catalog.append(
            {
                "label": display_labels.get(
                    label_key,
                    label.replace("_", " "),
                ),
                "key": label.replace("_", " "),
                "videos": [
                    {
                        "url": url_for(
                            "sample_video",
                            filename=f"{folder.name}/{video.name}",
                        ),
                        "poster_url": url_for(
                            "sample_video_poster",
                            filename=f"{folder.name}/{video.name}",
                        ),
                    }
                    for video in videos
                ],
            }
        )
    return catalog


def initialize_database():
    DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)
    with get_db_connection() as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL UNIQUE COLLATE NOCASE,
                display_name TEXT NOT NULL,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL DEFAULT 'user' CHECK (role IN ('user', 'admin')),
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        user_columns = {
            column["name"]
            for column in connection.execute("PRAGMA table_info(users)")
        }
        if "role" not in user_columns:
            connection.execute(
                "ALTER TABLE users ADD COLUMN role TEXT NOT NULL DEFAULT 'user' "
                "CHECK (role IN ('user', 'admin'))"
            )
        for column_name, column_def in (
            ("gender", "TEXT NOT NULL DEFAULT ''"),
            ("birth_date", "TEXT NOT NULL DEFAULT ''"),
            ("hometown", "TEXT NOT NULL DEFAULT ''"),
            ("user_type", "TEXT NOT NULL DEFAULT ''"),
        ):
            if column_name not in user_columns:
                connection.execute(
                    f"ALTER TABLE users ADD COLUMN {column_name} {column_def}"
                )
        connection.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS one_admin_account "
            "ON users(role) WHERE role = 'admin'"
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS reviews (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL UNIQUE,
                rating INTEGER NOT NULL CHECK (rating BETWEEN 1 AND 5),
                comment TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users (id)
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS contributions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                amount_vnd INTEGER NOT NULL CHECK (amount_vnd > 0),
                message TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users (id)
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS system_settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS page_visits (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                visited_at INTEGER NOT NULL,
                session_key TEXT NOT NULL DEFAULT '',
                endpoint TEXT NOT NULL DEFAULT '',
                visit_day TEXT NOT NULL DEFAULT ''
            )
            """
        )
        visit_columns = {
            column["name"]
            for column in connection.execute("PRAGMA table_info(page_visits)")
        }
        for column_name in ("session_key", "endpoint", "visit_day"):
            if column_name not in visit_columns:
                connection.execute(
                    f"ALTER TABLE page_visits ADD COLUMN {column_name} TEXT NOT NULL DEFAULT ''"
                )
        connection.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS page_visits_unique_session "
            "ON page_visits(session_key, endpoint, visit_day) "
            "WHERE session_key <> ''"
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS video_contributions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                original_name TEXT NOT NULL,
                stored_name TEXT NOT NULL,
                storage_path TEXT NOT NULL,
                meaning TEXT NOT NULL,
                note TEXT NOT NULL DEFAULT '',
                contributor_id INTEGER NOT NULL,
                submitted_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                status TEXT NOT NULL DEFAULT 'PENDING'
                    CHECK (status IN ('PENDING', 'APPROVED', 'REJECTED')),
                content_type TEXT NOT NULL DEFAULT '',
                size_bytes INTEGER NOT NULL DEFAULT 0,
                duration_seconds REAL NOT NULL DEFAULT 0,
                width INTEGER NOT NULL DEFAULT 0,
                height INTEGER NOT NULL DEFAULT 0,
                frame_count INTEGER NOT NULL DEFAULT 0,
                codec TEXT NOT NULL DEFAULT '',
                rejection_reason TEXT NOT NULL DEFAULT '',
                reviewed_by INTEGER,
                reviewed_at TEXT,
                promoted_label TEXT NOT NULL DEFAULT '',
                promoted_targets TEXT NOT NULL DEFAULT '',
                promoted_at TEXT,
                FOREIGN KEY (contributor_id) REFERENCES users (id),
                FOREIGN KEY (reviewed_by) REFERENCES users (id)
            )
            """
        )
        contribution_columns = {
            column["name"]
            for column in connection.execute("PRAGMA table_info(video_contributions)")
        }
        for column_name, column_def in (
            ("promoted_label", "TEXT NOT NULL DEFAULT ''"),
            ("promoted_targets", "TEXT NOT NULL DEFAULT ''"),
            ("promoted_at", "TEXT"),
        ):
            if column_name not in contribution_columns:
                connection.execute(
                    f"ALTER TABLE video_contributions ADD COLUMN {column_name} {column_def}"
                )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS page_visits_visited_at "
            "ON page_visits(visited_at)"
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS video_contributions_status "
            "ON video_contributions(status)"
        )
        connection.executemany(
            "INSERT OR IGNORE INTO system_settings (key, value) VALUES (?, ?)",
            DEFAULT_SYSTEM_SETTINGS.items(),
        )
        migrated_settings = connection.execute(
            "SELECT 1 FROM system_settings WHERE key = 'legacy_vietqr_imported'"
        ).fetchone()
        if migrated_settings is None:
            for key, value in LEGACY_VIETQR_SETTINGS.items():
                if value:
                    connection.execute(
                        "UPDATE system_settings SET value = ? WHERE key = ?",
                        (value, key),
                    )
            connection.execute(
                "INSERT INTO system_settings (key, value) "
                "VALUES ('legacy_vietqr_imported', '1')"
            )
        admin = connection.execute(
            "SELECT id FROM users WHERE role = 'admin'"
        ).fetchone()
        if admin is None:
            app.logger.warning(
                "No admin account exists yet. Start bat/App/run.bat to create one."
            )
    for directory in (
        VIDEO_TEMP_DIRECTORY,
        VIDEO_UPDATE_DIRECTORY,
        VIDEO_REJECTED_DIRECTORY,
    ):
        directory.mkdir(parents=True, exist_ok=True)


def get_system_settings():
    settings = DEFAULT_SYSTEM_SETTINGS.copy()
    with get_db_connection() as connection:
        rows = connection.execute(
            "SELECT key, value FROM system_settings"
        ).fetchall()
    settings.update({row["key"]: row["value"] for row in rows})
    return settings


def get_visit_stats():
    current_time = int(time.time())
    day_cutoff = current_time - VISIT_STATS_WINDOWS["day"]
    week_cutoff = current_time - VISIT_STATS_WINDOWS["week"]
    month_cutoff = current_time - VISIT_STATS_WINDOWS["month"]
    with get_db_connection() as connection:
        counts = connection.execute(
            """
            SELECT
                COALESCE(COUNT(DISTINCT CASE WHEN visited_at >= ? AND session_key <> '' THEN session_key END), 0)
                    AS day_visits,
                COALESCE(COUNT(DISTINCT CASE WHEN visited_at >= ? AND session_key <> '' THEN session_key END), 0)
                    AS week_visits,
                COALESCE(COUNT(DISTINCT CASE WHEN visited_at >= ? AND session_key <> '' THEN session_key END), 0)
                    AS month_visits
            FROM page_visits
            WHERE visited_at >= ?
            """,
            (day_cutoff, week_cutoff, month_cutoff, month_cutoff),
        ).fetchone()
    return {
        "day": counts["day_visits"],
        "week": counts["week_visits"],
        "month": counts["month_visits"],
    }


def record_page_visit(endpoint):
    visited_at = int(time.time())
    month_cutoff = visited_at - VISIT_STATS_WINDOWS["month"]
    session_key = session.get("_visit_session_key")
    if not session_key:
        session_key = secrets.token_urlsafe(24)
        session["_visit_session_key"] = session_key
    visit_day = time.strftime("%Y-%m-%d", time.gmtime(visited_at))
    with get_db_connection() as connection:
        connection.execute(
            """
            INSERT OR IGNORE INTO page_visits
                (visited_at, session_key, endpoint, visit_day)
            VALUES (?, ?, ?, ?)
            """,
            (visited_at, session_key, endpoint or "", visit_day),
        )
        connection.execute(
            "DELETE FROM page_visits WHERE visited_at < ?",
            (month_cutoff,),
        )


def csrf_token():
    token = session.get("_csrf_token")
    if token is None:
        token = secrets.token_urlsafe(32)
        session["_csrf_token"] = token
    return token


def validate_csrf_token():
    submitted_token = request.form.get("csrf_token") or request.headers.get(
        "X-CSRF-Token", ""
    )
    stored_token = session.get("_csrf_token", "")
    return bool(stored_token) and secrets.compare_digest(submitted_token, stored_token)


@app.context_processor
def inject_shared_template_data():
    settings = get_system_settings()
    return {
        "chatbot_configured": bool(settings.get("chatbot_api_key")),
        "csrf_token": csrf_token(),
    }


def login_required(view):
    @wraps(view)
    def wrapped_view(*args, **kwargs):
        if "user_id" not in session:
            if request.path.startswith("/api/"):
                return jsonify(error="Vui lòng đăng nhập để tiếp tục."), 401
            return redirect(url_for("login"))
        return view(*args, **kwargs)

    return wrapped_view


def admin_required(view):
    @wraps(view)
    @login_required
    def wrapped_view(*args, **kwargs):
        with get_db_connection() as connection:
            user = connection.execute(
                "SELECT role FROM users WHERE id = ?",
                (session["user_id"],),
            ).fetchone()
        if user is None:
            session.clear()
            return redirect(url_for("login"))
        if user["role"] != "admin":
            flash("Bạn không có quyền truy cập trang quản trị.", "error")
            return redirect(url_for("index"))
        return view(*args, **kwargs)

    return wrapped_view


@lru_cache(maxsize=1)
def get_sentence_translator():
    translator = SentenceTranslator.from_files(
        PARALLEL_CORPUS_DIRECTORY / "Vie10k.txt",
        PARALLEL_CORPUS_DIRECTORY / "VSL10k.txt",
    )
    if translator.skipped_pair_count:
        app.logger.warning(
            "Skipped %s non-lexical pairs in the Vietnamese–VSL corpus",
            translator.skipped_pair_count,
        )
    return translator


initialize_database()

mp_face_detection = mp.solutions.face_detection
mp_hands = mp.solutions.hands
mp_face_mesh = mp.solutions.face_mesh
expression_handler = ExpressionHandler()
model = ASLClassificationModel.load_model(str(BASE_DIR / "models" / MODEL_NAME))
temporal_model = None
if TEMPORAL_MODEL_PATH.is_file():
    temporal_model = TemporalClassificationModel.load_model(TEMPORAL_MODEL_PATH)
else:
    app.logger.warning(
        "The Model 2 temporal artifact is missing: %s",
        TEMPORAL_MODEL_PATH,
    )
face_detection = mp_face_detection.FaceDetection(
    model_selection=0,
    min_detection_confidence=MODEL_CONFIDENCE,
)
face_mesh = mp_face_mesh.FaceMesh(
    static_image_mode=False,
    max_num_faces=1,
    refine_landmarks=False,
    min_detection_confidence=MODEL_CONFIDENCE,
    min_tracking_confidence=MODEL_CONFIDENCE,
)
hands = mp_hands.Hands(
    static_image_mode=False,
    max_num_hands=2,
    model_complexity=0,
    min_detection_confidence=HAND_DETECTION_CONFIDENCE,
    min_tracking_confidence=HAND_DETECTION_CONFIDENCE,
)
inference_lock = Lock()
live_frame_counter = 0
live_face_mesh_results = None


@app.get("/")
@login_required
def index():
    settings = get_system_settings()
    with get_db_connection() as connection:
        user = connection.execute(
            "SELECT id, username, display_name, role, created_at FROM users WHERE id = ?",
            (session["user_id"],),
        ).fetchone()
    if user is None:
        session.clear()
        return redirect(url_for("login"))
    return render_template(
        "index.html",
        user=user,
        csrf_token=csrf_token(),
        active_page="studio",
        temporal_model_available=(
            settings["active_model"] == "2"
            and temporal_model is not None
        ),
        active_model=settings["active_model"],
    )


@app.get("/guide")
@login_required
def guide():
    with get_db_connection() as connection:
        user = connection.execute(
            "SELECT id, username, display_name, role, created_at FROM users WHERE id = ?",
            (session["user_id"],),
        ).fetchone()
    if user is None:
        session.clear()
        return redirect(url_for("login"))

    video_catalog = build_video_catalog()
    available_video_count = sum(bool(item["videos"]) for item in video_catalog)
    vocabulary_count = count_vocabulary_files()
    return render_template(
        "guide.html",
        user=user,
        csrf_token=csrf_token(),
        active_page="guide",
        video_catalog=video_catalog,
        vocabulary_count=vocabulary_count,
        video_count=sum(len(item["videos"]) for item in video_catalog),
        available_video_count=available_video_count,
        pending_video_count=vocabulary_count - available_video_count,
    )


@app.get("/news")
@login_required
def news():
    with get_db_connection() as connection:
        user = connection.execute(
            "SELECT id, username, display_name, role, created_at FROM users WHERE id = ?",
            (session["user_id"],),
        ).fetchone()
    if user is None:
        session.clear()
        return redirect(url_for("login"))

    news_cache_path = (
        Path("/tmp") / "signtalk-news.json"
        if os.environ.get("VERCEL")
        else BASE_DIR / "data" / "news_cache.json"
    )
    articles, errors = load_daily_news(
        news_cache_path,
        force=request.args.get("refresh") == "1",
    )
    try:
        news_page = max(1, int(request.args.get("page", 1)))
    except (TypeError, ValueError):
        news_page = 1
    news_page_size = 12
    news_page_count = max(1, (len(articles) + news_page_size - 1) // news_page_size)
    news_page = min(news_page, news_page_count)
    news_start = (news_page - 1) * news_page_size
    page_articles = articles[news_start:news_start + news_page_size]
    return render_template(
        "news.html",
        user=user,
        csrf_token=csrf_token(),
        active_page="news",
        articles=page_articles,
        news_total=len(articles),
        news_page=news_page,
        news_page_count=news_page_count,
        news_end=min(news_start + news_page_size, len(articles)),
        news_errors=errors,
    )


@app.route("/reviews", methods=["GET", "POST"])
@login_required
def reviews():
    if request.method == "POST":
        if not validate_csrf_token():
            flash("Phiên gửi đánh giá đã hết hạn. Vui lòng thử lại.", "error")
            return redirect(url_for("reviews"))

        try:
            rating = int(request.form.get("rating", ""))
        except ValueError:
            rating = 0
        comment = request.form.get("comment", "").strip()
        if not 1 <= rating <= 5:
            flash("Vui lòng chọn số sao từ 1 đến 5.", "error")
        elif not 3 <= len(comment) <= 1000:
            flash("Nhận xét cần dài từ 3 đến 1.000 ký tự.", "error")
        else:
            with get_db_connection() as connection:
                connection.execute(
                    """
                    INSERT INTO reviews (user_id, rating, comment)
                    VALUES (?, ?, ?)
                    ON CONFLICT(user_id) DO UPDATE SET
                        rating = excluded.rating,
                        comment = excluded.comment,
                        created_at = CURRENT_TIMESTAMP
                    """,
                    (session["user_id"], rating, comment),
                )
            flash("Cảm ơn bạn đã gửi đánh giá!", "success")
            return redirect(url_for("reviews"))

    with get_db_connection() as connection:
        user = connection.execute(
            "SELECT id, username, display_name, role FROM users WHERE id = ?",
            (session["user_id"],),
        ).fetchone()
        if user is None:
            session.clear()
            return redirect(url_for("login"))
        review_stats = connection.execute(
            "SELECT COUNT(*) AS count, AVG(rating) AS average FROM reviews"
        ).fetchone()
        review_list = connection.execute(
            """
            SELECT reviews.id, reviews.rating, reviews.comment, reviews.created_at,
                   users.display_name
            FROM reviews
            JOIN users ON users.id = reviews.user_id
            ORDER BY reviews.created_at DESC, reviews.id DESC
            """
        ).fetchall()
        own_review = connection.execute(
            "SELECT rating, comment FROM reviews WHERE user_id = ?",
            (user["id"],),
        ).fetchone()

    return render_template(
        "reviews.html",
        user=user,
        csrf_token=csrf_token(),
        active_page="reviews",
        review_count=review_stats["count"],
        average_rating=review_stats["average"] or 0,
        review_list=review_list,
        own_review=own_review,
    )


@app.post("/reviews/<int:review_id>/delete")
@admin_required
def delete_review(review_id):
    if not validate_csrf_token():
        flash("Phiên quản trị đã hết hạn. Vui lòng thử lại.", "error")
        return redirect(url_for("reviews"))
    with get_db_connection() as connection:
        connection.execute("DELETE FROM reviews WHERE id = ?", (review_id,))
    flash("Đã xóa đánh giá.", "success")
    return redirect(url_for("reviews"))


@app.route("/admin", methods=["GET", "POST"])
@admin_required
def admin():
    if request.method == "POST":
        if not validate_csrf_token():
            flash("Phiên quản trị đã hết hạn. Vui lòng thử lại.", "error")
            return redirect(url_for("admin"))

        selected_model = request.form.get("active_model", "")
        bank_id = request.form.get("vietqr_bank_id", "").strip()
        account_no = request.form.get("vietqr_account_no", "").strip()
        account_name = request.form.get("vietqr_account_name", "").strip()
        chatbot_api_key = request.form.get("chatbot_api_key", "").strip()
        chatbot_api_url = request.form.get("chatbot_api_url", "").strip()
        chatbot_model = request.form.get("chatbot_model", "").strip()
        if selected_model not in {"1", "2"}:
            flash("Vui lòng chọn một mô hình hợp lệ.", "error")
        elif (
            selected_model == "2"
            and temporal_model is None
            and get_system_settings()["active_model"] != "2"
        ):
            flash("Model 2 chưa khả dụng vì máy chủ chưa có tệp mô hình.", "error")
        elif any((bank_id, account_no, account_name)) and not all(
            (bank_id, account_no, account_name)
        ):
            flash("Hãy nhập đủ cả ba thông tin VietQR hoặc để trống cả ba.", "error")
        elif bank_id and not re.fullmatch(r"[A-Za-z0-9._-]{2,20}", bank_id):
            flash("Mã ngân hàng không hợp lệ.", "error")
        elif account_no and not re.fullmatch(r"[0-9]{1,30}", account_no):
            flash("Số tài khoản chỉ được chứa từ 1 đến 30 chữ số.", "error")
        elif account_name and (
            not 2 <= len(account_name) <= 100
            or any(ord(character) < 32 for character in account_name)
        ):
            flash("Tên chủ tài khoản cần dài từ 2 đến 100 ký tự.", "error")
        else:
            settings = {
                "active_model": selected_model,
                "vietqr_bank_id": bank_id,
                "vietqr_account_no": account_no,
                "vietqr_account_name": account_name,
                "chatbot_api_key": chatbot_api_key,
                "chatbot_api_url": chatbot_api_url or "https://api.openai.com/v1/chat/completions",
                "chatbot_model": chatbot_model or "gpt-4o-mini",
            }
            with get_db_connection() as connection:
                connection.executemany(
                    """
                    INSERT INTO system_settings (key, value) VALUES (?, ?)
                    ON CONFLICT(key) DO UPDATE SET value = excluded.value
                    """,
                    settings.items(),
                )
            flash("Đã lưu cấu hình hệ thống.", "success")
            return redirect(url_for("admin"))

    settings = get_system_settings()
    with get_db_connection() as connection:
        user = connection.execute(
            "SELECT id, username, display_name, role FROM users WHERE id = ?",
            (session["user_id"],),
        ).fetchone()
        registered_users = connection.execute(
            "SELECT username FROM users WHERE role = 'user' ORDER BY username COLLATE NOCASE"
        ).fetchall()
        user_type_stats = connection.execute(
            """
            SELECT
                SUM(CASE WHEN user_type = 'deaf' THEN 1 ELSE 0 END) AS deaf,
                SUM(CASE WHEN user_type = 'family' THEN 1 ELSE 0 END) AS family,
                SUM(CASE WHEN user_type = 'general' THEN 1 ELSE 0 END) AS general,
                SUM(CASE WHEN user_type = '' OR user_type IS NULL THEN 1 ELSE 0 END) AS unspecified
            FROM users WHERE role = 'user'
            """
        ).fetchone()
    if user is None:
        session.clear()
        return redirect(url_for("login"))
    return render_template(
        "admin.html",
        user=user,
        csrf_token=csrf_token(),
        active_page="admin",
        settings=settings,
        temporal_model_available=temporal_model is not None,
        visit_stats=get_visit_stats(),
        registered_users=registered_users,
        user_type_stats=user_type_stats,
    )


@app.route("/contribute", methods=["GET", "POST"])
@login_required
def contribute():
    settings = get_system_settings()
    bank_id = settings["vietqr_bank_id"]
    account_no = settings["vietqr_account_no"]
    account_name = settings["vietqr_account_name"]
    vietqr_configured = all((bank_id, account_no, account_name))
    payment_info = None
    form_amount = ""
    form_message = ""
    if request.method == "POST":
        if not validate_csrf_token():
            flash("Phiên gửi đóng góp đã hết hạn. Vui lòng thử lại.", "error")
            return redirect(url_for("contribute"))

        form_amount = request.form.get("amount_vnd", "")
        form_message = request.form.get("message", "").strip()
        try:
            amount = int(form_amount)
        except ValueError:
            amount = 0
        if not 0 < amount <= 9223372036854775807:
            flash("Số tiền phải lớn hơn 0 và nằm trong giới hạn cho phép.", "error")
        elif not form_message:
            flash("Vui lòng nhập nội dung chuyển khoản.", "error")
        elif len(form_message) > 500:
            flash("Lời nhắn không được vượt quá 500 ký tự.", "error")
        elif not vietqr_configured:
            flash(
                "Chưa cấu hình tài khoản nhận tiền VietQR. Vui lòng liên hệ quản trị viên.",
                "error",
            )
        else:
            with get_db_connection() as connection:
                cursor = connection.execute(
                    """
                    INSERT INTO contributions (user_id, amount_vnd, message)
                    VALUES (?, ?, ?)
                    """,
                    (session["user_id"], amount, form_message),
                )
            session["contribution_qr_id"] = cursor.lastrowid
            flash(
                "Đã tạo mã QR. Vui lòng kiểm tra đúng người nhận và số tiền trong ứng dụng ngân hàng.",
                "success",
            )
            return redirect(url_for("contribute"))

    payment_id = session.pop("contribution_qr_id", None)
    with get_db_connection() as connection:
        user = connection.execute(
            "SELECT id, username, display_name, role FROM users WHERE id = ?",
            (session["user_id"],),
        ).fetchone()
        if user is None:
            session.clear()
            return redirect(url_for("login"))
        contribution_stats = connection.execute(
            """
            SELECT COUNT(*) AS count, COALESCE(SUM(amount_vnd), 0) AS total
            FROM contributions
            """
        ).fetchone()
        if payment_id is not None and vietqr_configured:
            contribution = connection.execute(
                """
                SELECT amount_vnd, message FROM contributions
                WHERE id = ? AND user_id = ?
                """,
                (payment_id, user["id"]),
            ).fetchone()
            if contribution:
                form_amount = str(contribution["amount_vnd"])
                form_message = contribution["message"]
                qr_parameters = urlencode(
                    {
                        "amount": contribution["amount_vnd"],
                        "addInfo": contribution["message"],
                        "accountName": account_name,
                    }
                )
                qr_path = "-".join(
                    quote(value, safe="")
                    for value in (
                        bank_id,
                        account_no,
                        "compact2.png",
                    )
                )
                payment_info = {
                    "amount": contribution["amount_vnd"],
                    "message": contribution["message"],
                    "account_name": account_name,
                    "qr_url": (
                        f"https://img.vietqr.io/image/{qr_path}?{qr_parameters}"
                    ),
                }

    return render_template(
        "contribute.html",
        user=user,
        csrf_token=csrf_token(),
        active_page="contribute",
        contribution_count=contribution_stats["count"],
        contribution_total=contribution_stats["total"],
        payment_info=payment_info,
        form_amount=form_amount,
        form_message=form_message,
        vietqr_configured=vietqr_configured,
    )


@app.route("/share-signs", methods=["GET", "POST"])
@login_required
@limiter.limit("10 per minute; 30 per hour", methods=["POST"])
def share_signs():
    if request.method == "POST":
        if not validate_csrf_token():
            flash("Phiên gửi video đã hết hạn. Vui lòng thử lại.", "error")
            return redirect(url_for("share_signs"))

        meaning = request.form.get("meaning", "").strip()
        note = request.form.get("note", "").strip()
        uploaded = request.files.get("video")
        if not meaning or len(meaning) > 120:
            flash("Vui lòng nhập nghĩa của ký hiệu từ 1 đến 120 ký tự.", "error")
        elif len(note) > 1000:
            flash("Ghi chú không được vượt quá 1.000 ký tự.", "error")
        elif uploaded is None or not uploaded.filename:
            flash("Vui lòng chọn hoặc quay một video để gửi.", "error")
        else:
            supplied_name = Path(uploaded.filename).name
            supplied_suffix = Path(supplied_name).suffix.lower()
            if supplied_suffix not in VIDEO_EXTENSIONS:
                flash("Định dạng video không được hỗ trợ. Hãy dùng MP4, MOV, M4V hoặc WebM.", "error")
            elif uploaded.content_type not in {
                "video/mp4",
                "video/quicktime",
                "video/x-m4v",
                "video/webm",
                "application/octet-stream",
                "",
            }:
                flash("Nội dung tải lên không được nhận diện là video.", "error")
            else:
                stored_name = f"{uuid.uuid4().hex}{supplied_suffix}"
                destination = VIDEO_TEMP_DIRECTORY / stored_name
                destination.parent.mkdir(parents=True, exist_ok=True)
                uploaded.save(destination)
                size_bytes = destination.stat().st_size
                technical, validation_error = validate_contribution_video(
                    destination,
                    size_bytes,
                )
                if validation_error:
                    destination.unlink(missing_ok=True)
                    flash(validation_error, "error")
                else:
                    with get_db_connection() as connection:
                        connection.execute(
                            """
                            INSERT INTO video_contributions (
                                original_name, stored_name, storage_path, meaning, note,
                                contributor_id, status, content_type, size_bytes,
                                duration_seconds, width, height, frame_count, codec
                            ) VALUES (?, ?, ?, ?, ?, ?, 'PENDING', ?, ?, ?, ?, ?, ?, ?)
                            """,
                            (
                                supplied_name,
                                stored_name,
                                str(destination),
                                meaning,
                                note,
                                session["user_id"],
                                uploaded.content_type or "",
                                size_bytes,
                                technical["duration_seconds"],
                                technical["width"],
                                technical["height"],
                                technical["frame_count"],
                                technical["codec"],
                            ),
                        )
                    flash("Video đã được gửi và đang chờ quản trị viên duyệt.", "success")
                    return redirect(url_for("share_signs"))

    with get_db_connection() as connection:
        user = connection.execute(
            "SELECT id, username, display_name, role FROM users WHERE id = ?",
            (session["user_id"],),
        ).fetchone()
        if user is None:
            session.clear()
            return redirect(url_for("login"))
        own_videos = connection.execute(
            """
            SELECT id, original_name, meaning, note, submitted_at, status,
                   rejection_reason, duration_seconds, width, height,
                   size_bytes, reviewed_at
            FROM video_contributions
            WHERE contributor_id = ?
            ORDER BY submitted_at DESC, id DESC
            """,
            (user["id"],),
        ).fetchall()

    return render_template(
        "share_signs.html",
        user=user,
        csrf_token=csrf_token(),
        active_page="share-signs",
        own_videos=own_videos,
    )


@app.get("/contribution-videos/<kind>/<stored_name>")
@login_required
def contribution_video(kind, stored_name):
    directory_by_kind = {
        "temp": VIDEO_TEMP_DIRECTORY,
        "update": VIDEO_UPDATE_DIRECTORY,
        "rejected": VIDEO_REJECTED_DIRECTORY,
    }
    if kind not in directory_by_kind:
        return jsonify(error="Loại video không hợp lệ."), 404

    with get_db_connection() as connection:
        user = connection.execute(
            "SELECT role FROM users WHERE id = ?",
            (session["user_id"],),
        ).fetchone()
        contribution = connection.execute(
            """
            SELECT contributor_id, status
            FROM video_contributions
            WHERE stored_name = ?
            """,
            (stored_name,),
        ).fetchone()
    if user is None or contribution is None:
        return jsonify(error="Không tìm thấy video."), 404
    if user["role"] != "admin" and contribution["contributor_id"] != session["user_id"]:
        return jsonify(error="Bạn không có quyền xem video này."), 403

    expected_status = {
        "temp": "PENDING",
        "update": "APPROVED",
        "rejected": "REJECTED",
    }[kind]
    if contribution["status"] != expected_status:
        return jsonify(error="Trạng thái video không khớp khu vực lưu trữ."), 404
    return send_from_directory(directory_by_kind[kind], stored_name, conditional=True)


@app.route("/admin/videos", methods=["GET", "POST"])
@admin_required
def admin_videos():
    if request.method == "POST":
        if not validate_csrf_token():
            flash("Phiên duyệt video đã hết hạn. Vui lòng thử lại.", "error")
            return redirect(url_for("admin_videos"))

        try:
            video_id = int(request.form.get("video_id", ""))
        except ValueError:
            video_id = 0
        action = request.form.get("action", "")
        with get_db_connection() as connection:
            video = connection.execute(
                "SELECT * FROM video_contributions WHERE id = ?",
                (video_id,),
            ).fetchone()
        if video is None:
            flash("Không tìm thấy video cần xử lý.", "error")
        elif action == "approve":
            if video["status"] != "PENDING":
                flash("Video không còn ở trạng thái chờ duyệt.", "error")
            else:
                source = Path(video["storage_path"])
                if not source.is_file():
                    flash("Không tìm thấy tệp video tạm để duyệt.", "error")
                else:
                    destination = VIDEO_UPDATE_DIRECTORY / video["stored_name"]
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    shutil.move(str(source), str(destination))
                    try:
                        with get_db_connection() as connection:
                            connection.execute(
                                """
                                UPDATE video_contributions
                                SET status = 'APPROVED', storage_path = ?,
                                    reviewed_by = ?, reviewed_at = CURRENT_TIMESTAMP,
                                    rejection_reason = ''
                                WHERE id = ? AND status = 'PENDING'
                                """,
                                (str(destination), session["user_id"], video_id),
                            )
                    except Exception:
                        shutil.move(str(destination), str(source))
                        raise
                    flash("Đã duyệt video và chuyển vào kho Video_update.", "success")
        elif action == "reject":
            if video["status"] != "PENDING":
                flash("Video không còn ở trạng thái chờ duyệt.", "error")
            else:
                reason = request.form.get("rejection_reason", "").strip()
                if not 3 <= len(reason) <= 1000:
                    flash("Lý do từ chối cần dài từ 3 đến 1.000 ký tự.", "error")
                else:
                    source = Path(video["storage_path"])
                    destination = VIDEO_REJECTED_DIRECTORY / video["stored_name"]
                    if not source.is_file():
                        flash("Không tìm thấy tệp video tạm để từ chối.", "error")
                    else:
                        destination.parent.mkdir(parents=True, exist_ok=True)
                        shutil.move(str(source), str(destination))
                        try:
                            with get_db_connection() as connection:
                                connection.execute(
                                    """
                                    UPDATE video_contributions
                                    SET status = 'REJECTED', storage_path = ?,
                                        rejection_reason = ?, reviewed_by = ?,
                                        reviewed_at = CURRENT_TIMESTAMP
                                    WHERE id = ? AND status = 'PENDING'
                                    """,
                                    (
                                        str(destination),
                                        reason,
                                        session["user_id"],
                                        video_id,
                                    ),
                                )
                        except Exception:
                            shutil.move(str(destination), str(source))
                            raise
                        flash("Đã từ chối video và lưu lý do kiểm duyệt.", "success")
        elif action == "promote":
            if video is None or video["status"] != "APPROVED":
                flash("Chỉ có thể phân loại video đã được duyệt.", "error")
            else:
                class_label = request.form.get("class_label", "").strip() or video["meaning"]
                target_train = request.form.get("target_train") == "1"
                target_sample = request.form.get("target_sample") == "1"
                if not target_train and not target_sample:
                    flash("Hãy chọn ít nhất một thư mục đích (Videos_Train hoặc Video_mau).", "error")
                else:
                    source = Path(video["storage_path"])
                    if not source.is_file():
                        source = VIDEO_UPDATE_DIRECTORY / video["stored_name"]
                    try:
                        class_name, created_paths = promote_video_file(
                            source,
                            class_label,
                            train_root=VIDEO_TRAIN_DIRECTORY if target_train else None,
                            sample_root=VIDEO_SAMPLE_DIRECTORY if target_sample else None,
                        )
                    except (FileNotFoundError, ValueError) as error:
                        flash(str(error), "error")
                    else:
                        targets_summary = ", ".join(
                            f"{'Videos_Train' if key == 'train' else 'Video_mau'}/{class_name}/{path.name}"
                            for key, path in created_paths.items()
                        )
                        with get_db_connection() as connection:
                            connection.execute(
                                """
                                UPDATE video_contributions
                                SET promoted_label = ?, promoted_targets = ?,
                                    promoted_at = CURRENT_TIMESTAMP
                                WHERE id = ? AND status = 'APPROVED'
                                """,
                                (class_name, targets_summary, video_id),
                            )
                        flash(
                            f"Đã gán nhãn lớp '{class_name}' và đưa vào: {targets_summary}.",
                            "success",
                        )
        else:
            flash("Hành động kiểm duyệt không hợp lệ.", "error")
        return redirect(url_for("admin_videos"))

    with get_db_connection() as connection:
        user = connection.execute(
            "SELECT id, username, display_name, role FROM users WHERE id = ?",
            (session["user_id"],),
        ).fetchone()
        pending_videos = connection.execute(
            """
            SELECT v.*, u.username, u.display_name
            FROM video_contributions v
            JOIN users u ON u.id = v.contributor_id
            WHERE v.status = 'PENDING'
            ORDER BY v.submitted_at DESC, v.id DESC
            """
        ).fetchall()
        approved_videos = connection.execute(
            """
            SELECT v.*, u.username, u.display_name
            FROM video_contributions v
            JOIN users u ON u.id = v.contributor_id
            WHERE v.status = 'APPROVED'
            ORDER BY (v.promoted_label != '') ASC, v.reviewed_at DESC, v.id DESC
            LIMIT 100
            """
        ).fetchall()
        history_videos = connection.execute(
            """
            SELECT v.*, u.username, u.display_name,
                   reviewer.username AS reviewer_username,
                   reviewer.display_name AS reviewer_name
            FROM video_contributions v
            JOIN users u ON u.id = v.contributor_id
            LEFT JOIN users reviewer ON reviewer.id = v.reviewed_by
            WHERE v.status IN ('APPROVED', 'REJECTED')
            ORDER BY v.reviewed_at DESC, v.id DESC
            LIMIT 200
            """
        ).fetchall()
    return render_template(
        "admin_videos.html",
        user=user,
        csrf_token=csrf_token(),
        active_page="admin-videos",
        pending_videos=pending_videos,
        approved_videos=approved_videos,
        history_videos=history_videos,
        class_choices=build_known_class_choices(),
    )


@app.route("/login", methods=["GET", "POST"])
@limiter.limit("10 per minute; 30 per hour", methods=["POST"])
def login():
    if "user_id" in session:
        return redirect(url_for("index"))
    if request.method == "POST":
        if not validate_csrf_token():
            flash("Phiên đăng nhập đã hết hạn. Vui lòng thử lại.", "error")
            return redirect(url_for("login"))
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        with get_db_connection() as connection:
            user = connection.execute(
                "SELECT id, password_hash FROM users WHERE username = ?",
                (username,),
            ).fetchone()
        if user is None or not check_password_hash(user["password_hash"], password):
            flash("Tên đăng nhập hoặc mật khẩu không chính xác.", "error")
        else:
            session.clear()
            session["user_id"] = user["id"]
            return redirect(url_for("index"))
    return render_template("auth.html", mode="login", csrf_token=csrf_token())


@app.route("/register", methods=["GET", "POST"])
@limiter.limit("5 per minute; 20 per hour", methods=["POST"])
def register():
    if "user_id" in session:
        return redirect(url_for("index"))
    if request.method == "POST":
        if not validate_csrf_token():
            flash("Phiên đăng ký đã hết hạn. Vui lòng thử lại.", "error")
            return redirect(url_for("register"))
        username = request.form.get("username", "").strip()
        display_name = request.form.get("display_name", "").strip()
        password = request.form.get("password", "")

        if not re.fullmatch(r"[A-Za-z0-9_.-]{3,32}", username):
            flash("Tên đăng nhập cần dài 3–32 ký tự, chỉ gồm chữ không dấu, số, dấu chấm, gạch ngang hoặc gạch dưới.", "error")
        elif not 2 <= len(display_name) <= 60:
            flash("Tên hiển thị cần dài từ 2 đến 60 ký tự.", "error")
        elif not 8 <= len(password) <= 128:
            flash("Mật khẩu cần dài từ 8 đến 128 ký tự.", "error")
        else:
            try:
                with get_db_connection() as connection:
                    cursor = connection.execute(
                        """
                        INSERT INTO users (username, display_name, password_hash)
                        VALUES (?, ?, ?)
                        """,
                        (username, display_name, generate_password_hash(password)),
                    )
                session.clear()
                session["user_id"] = cursor.lastrowid
                return redirect(url_for("index"))
            except sqlite3.IntegrityError:
                flash("Tên đăng nhập này đã được sử dụng.", "error")
    return render_template("auth.html", mode="register", csrf_token=csrf_token())


@app.post("/logout")
@login_required
def logout():
    if not validate_csrf_token():
        flash("Không thể đăng xuất do phiên không hợp lệ. Vui lòng thử lại.", "error")
        return redirect(url_for("index"))
    session.clear()
    return redirect(url_for("login"))


@app.route("/profile", methods=["GET", "POST"])
@login_required
def profile():
    if request.method == "POST":
        if not validate_csrf_token():
            flash("Phiên hồ sơ đã hết hạn. Vui lòng thử lại.", "error")
            return redirect(url_for("profile"))
        gender = request.form.get("gender", "").strip()
        birth_date = request.form.get("birth_date", "").strip()
        hometown = request.form.get("hometown", "").strip()
        user_type = request.form.get("user_type", "").strip()
        if gender not in {"", "male", "female", "other"}:
            flash("Giới tính không hợp lệ.", "error")
            return redirect(url_for("profile"))
        if birth_date:
            try:
                datetime.date.fromisoformat(birth_date)
            except (TypeError, ValueError):
                flash("Ngày sinh không hợp lệ.", "error")
                return redirect(url_for("profile"))
        if len(hometown) > 120:
            flash("Quê quán tối đa 120 ký tự.", "error")
            return redirect(url_for("profile"))
        if user_type not in {"", "deaf", "family", "general"}:
            flash("Thông tin đối tượng sử dụng không hợp lệ.", "error")
            return redirect(url_for("profile"))
        with get_db_connection() as connection:
            connection.execute(
                """
                UPDATE users
                SET gender = ?, birth_date = ?, hometown = ?, user_type = ?
                WHERE id = ?
                """,
                (gender, birth_date, hometown, user_type, session["user_id"]),
            )
        flash("Đã lưu hồ sơ.", "success")
        return redirect(url_for("profile"))

    with get_db_connection() as connection:
        user = connection.execute(
            """
            SELECT id, username, display_name, role, gender, birth_date, hometown, user_type
            FROM users WHERE id = ?
            """,
            (session["user_id"],),
        ).fetchone()
    if user is None:
        session.clear()
        return redirect(url_for("login"))
    return render_template(
        "profile.html",
        user=user,
        csrf_token=csrf_token(),
        active_page="profile",
    )


@app.get("/chatbot")
@login_required
def chatbot_page():
    settings = get_system_settings()
    with get_db_connection() as connection:
        user = connection.execute(
            "SELECT id, username, display_name, role FROM users WHERE id = ?",
            (session["user_id"],),
        ).fetchone()
    if user is None:
        session.clear()
        return redirect(url_for("login"))
    return render_template(
        "chatbot.html",
        user=user,
        csrf_token=csrf_token(),
        active_page="chatbot",
        chatbot_configured=bool(settings.get("chatbot_api_key")),
    )


@app.post("/api/chatbot")
@login_required
@limiter.limit("20 per minute", methods=["POST"])
def chatbot():
    if not validate_csrf_token():
        return jsonify(error="Phiên đã hết hạn. Vui lòng tải lại trang."), 400
    if not request.is_json:
        return jsonify(error="Yêu cầu không hợp lệ."), 400
    payload = request.get_json(silent=True) or {}
    message = str(payload.get("message", "")).strip()
    if not message:
        return jsonify(error="Hãy nhập nội dung cần hỏi."), 400
    if len(message) > 2000:
        return jsonify(error="Tin nhắn tối đa 2.000 ký tự."), 400
    settings = get_system_settings()
    api_key = settings.get("chatbot_api_key", "").strip()
    api_url = settings.get("chatbot_api_url", "").strip()
    model = settings.get("chatbot_model", "").strip()
    if not api_key or not api_url or not model:
        return jsonify(error="Chatbot chưa được quản trị viên cấu hình."), 503

    is_gemini = "generativelanguage.googleapis.com" in api_url.lower()
    if is_gemini:
        gemini_url = api_url
        if "{model}" in gemini_url:
            gemini_url = gemini_url.replace("{model}", model)
        if "/models/" not in gemini_url and model:
            gemini_url = gemini_url.rstrip("/") + f"/models/{model}:generateContent"
        parsed = urlsplit(gemini_url)
        query = parse_qs(parsed.query)
        if "key" not in query:
            query["key"] = [api_key]
            gemini_url = urlunsplit(
                (parsed.scheme, parsed.netloc, parsed.path, urlencode(query, doseq=True), parsed.fragment)
            )
        request_payload = json.dumps({
            "systemInstruction": {
                "parts": [{"text": "Bạn là trợ lý hỗ trợ người dùng SignTalk bằng tiếng Việt. Trả lời ngắn gọn, hữu ích."}]
            },
            "contents": [{"role": "user", "parts": [{"text": message}]}],
        }).encode("utf-8")
        api_request = urllib.request.Request(
            gemini_url,
            data=request_payload,
            headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
            method="POST",
        )
    else:
        request_payload = json.dumps({
            "model": model,
            "messages": [
                {"role": "system", "content": "Bạn là trợ lý hỗ trợ người dùng SignTalk bằng tiếng Việt. Trả lời ngắn gọn, hữu ích."},
                {"role": "user", "content": message},
            ],
        }).encode("utf-8")
        api_request = urllib.request.Request(
            api_url,
            data=request_payload,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {api_key}",
            },
            method="POST",
        )
    try:
        with urllib.request.urlopen(api_request, timeout=60) as api_response:
            data = json.loads(api_response.read().decode("utf-8"))
        if is_gemini:
            answer = (
                data.get("candidates", [{}])[0]
                .get("content", {})
                .get("parts", [{}])[0]
                .get("text", "")
            )
        else:
            answer = (
                data.get("choices", [{}])[0]
                .get("message", {})
                .get("content", "")
            )
        if not answer:
            return jsonify(error="Dịch vụ chatbot không trả lời được."), 502
        return jsonify(answer=answer)
    except urllib.error.HTTPError as error:
        try:
            detail = json.loads(error.read().decode("utf-8"))
            api_message = detail.get("error", {}).get("message", "")
        except (UnicodeDecodeError, json.JSONDecodeError, AttributeError):
            api_message = ""
        provider_hint = "Gemini" if is_gemini else "API"
        if api_message:
            return jsonify(error=f"{provider_hint} từ chối yêu cầu: {api_message[:300]}"), 502
        return jsonify(error=f"{provider_hint} từ chối yêu cầu (HTTP {error.code}). Kiểm tra key, model và quyền API."), 502
    except TimeoutError:
        return jsonify(error="Dịch vụ chatbot phản hồi quá lâu (timeout). Hãy thử lại hoặc đổi model/endpoint."), 504
    except urllib.error.URLError as error:
        reason = getattr(error, "reason", error)
        return jsonify(error=f"Không thể kết nối dịch vụ chatbot ({reason}). Hãy kiểm tra mạng, DNS/TLS và endpoint API."), 502
    except (json.JSONDecodeError, IndexError, AttributeError, KeyError):
        return jsonify(error="Dịch vụ chatbot trả dữ liệu không đúng định dạng."), 502


@app.get("/audio/<path:filename>")
@login_required
def audio_file(filename):
    return send_from_directory(AUDIO_DIRECTORY, filename, conditional=True)


@app.get("/sample-videos/<path:filename>")
@login_required
def sample_video(filename):
    return send_from_directory(VIDEO_SAMPLE_DIRECTORY, filename, conditional=True)


@app.get("/sample-video-posters/<path:filename>")
@login_required
def sample_video_poster(filename):
    video_path = (VIDEO_SAMPLE_DIRECTORY / filename).resolve()
    try:
        video_path.relative_to(VIDEO_SAMPLE_DIRECTORY.resolve())
    except ValueError:
        return "Không tìm thấy poster.", 404
    if not video_path.is_file():
        return "Không tìm thấy video.", 404

    poster_directory = (BASE_DIR / "data" / "video_posters").resolve()
    poster_directory.mkdir(parents=True, exist_ok=True)
    poster_path = poster_directory / (
        hashlib.sha256(filename.encode("utf-8")).hexdigest() + ".jpg"
    )
    if poster_path.is_file():
        try:
            if poster_path.stat().st_mtime >= video_path.stat().st_mtime:
                return send_from_directory(poster_directory, poster_path.name, conditional=True)
        except OSError:
            pass

    capture = cv2.VideoCapture(str(video_path))
    success, frame = capture.read()
    capture.release()
    if not success or frame is None:
        return "Không thể tạo poster.", 404
    encoded, image = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 88])
    if not encoded:
        return "Không thể tạo poster.", 500
    try:
        poster_path.write_bytes(image.tobytes())
    except OSError:
        pass
    return Response(image.tobytes(), mimetype="image/jpeg")


@app.post("/api/translate")
@login_required
def translate_sentence():
    if not validate_csrf_token():
        return jsonify(error="Phiên yêu cầu đã hết hạn. Vui lòng tải lại trang."), 400
    if not request.is_json:
        return jsonify(error="Yêu cầu phải có nội dung JSON hợp lệ."), 400

    payload = request.get_json(silent=True)
    signs = payload.get("signs") if isinstance(payload, dict) else None
    if (
        not isinstance(signs, list)
        or not signs
        or len(signs) > 60
        or any(
            not isinstance(sign, str) or not sign.strip() or len(sign) > 100
            for sign in signs
        )
    ):
        return jsonify(
            error="Câu cần có từ 1 đến 60 ký hiệu hợp lệ."
        ), 400

    try:
        translator = get_sentence_translator()
    except FileNotFoundError:
        app.logger.exception("Không tìm thấy các tệp corpus Việt–VSL")
        return jsonify(error="Không tìm thấy dữ liệu corpus Việt–VSL trên máy chủ."), 503
    except ValueError:
        app.logger.exception("Corpus Việt–VSL không hợp lệ")
        return jsonify(error="Dữ liệu corpus Việt–VSL không hợp lệ."), 503

    try:
        result = translator.translate(signs)
    except ValueError as error:
        return jsonify(error=str(error)), 400

    return jsonify(
        matched=result["matched"],
        ambiguous=result["ambiguous"],
        translation=result["translation"],
        matched_vsl=result["matched_vsl"],
        similarity=result["similarity"],
    )


@app.post("/api/predict")
@login_required
@limiter.limit("600 per minute", methods=["POST"])
def predict():
    global live_frame_counter, live_face_mesh_results

    if not validate_csrf_token():
        return jsonify(error="Phiên nhận diện đã hết hạn. Vui lòng tải lại trang."), 400
    settings = get_system_settings()
    if settings["active_model"] == "2" and temporal_model is None:
        return jsonify(error="Model 2 chưa được cài đặt trên máy chủ."), 503

    image_bytes = request.get_data()
    if not image_bytes:
        return jsonify(error="Không nhận được hình ảnh từ camera."), 400

    image = cv2.imdecode(np.frombuffer(image_bytes, dtype=np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        return jsonify(error="Ảnh gửi lên không hợp lệ."), 400

    max_width = 640
    max_height = 480
    scale = min(1.0, max_width / image.shape[1], max_height / image.shape[0])
    if scale < 1.0:
        image = cv2.resize(
            image,
            (max(1, round(image.shape[1] * scale)), max(1, round(image.shape[0] * scale))),
            interpolation=cv2.INTER_AREA,
        )

    rgb_image = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)

    try:
        with inference_lock:
            live_frame_counter += 1
            face_results = face_detection.process(rgb_image)
            if live_frame_counter % 3 == 1:
                live_face_mesh_results = face_mesh.process(rgb_image)
            face_mesh_results = live_face_mesh_results
            hand_results = hands.process(rgb_image)
            face_landmarks = (
                np.array(
                    [
                        [landmark.x, landmark.y]
                        for landmark in face_mesh_results.multi_face_landmarks[0].landmark
                    ],
                    dtype=np.float32,
                ).flatten()
                if face_mesh_results and face_mesh_results.multi_face_landmarks
                else None
            )
            face_detected = bool(
                (face_mesh_results and face_mesh_results.multi_face_landmarks)
                or face_results.detections
            )
            face_center = (
                extract_face_result(face_results).tolist()
                if face_detected
                else None
            )
            if face_landmarks is not None and (
                face_center is None or not face_results.detections
            ):
                face_center = face_landmarks.reshape(-1, 2).mean(axis=0).tolist()
            if not hand_results.multi_hand_landmarks:
                return jsonify(
                    label=None,
                    display_label="Đưa tay vào khung hình",
                    face_detected=face_detected,
                    face_center=face_center,
                    face_landmarks=(
                        face_landmarks.tolist() if face_landmarks is not None else None
                    ),
                    hands_detected=False,
                    hand_landmarks=None,
                )
            hand_landmarks = extract_hand_result(mp_hands, hand_results)
            sequence_features = extract_features(
                mp_hands,
                face_results,
                hand_results,
            )
            expression = model.predict(sequence_features)
    except Exception:
        app.logger.exception("Lỗi khi xử lý khung hình camera")
        return jsonify(error="Không thể phân tích khung hình. Vui lòng thử lại."), 500

    return jsonify(
        label=expression,
        display_label=expression_handler.MAPPING.get(expression, str(expression)),
        audio_url=(
            url_for(
                "audio_file",
                filename=AUDIO_FILES_BY_LABEL[normalize_label(str(expression))],
            )
            if normalize_label(str(expression)) in AUDIO_FILES_BY_LABEL
            else None
        ),
        face_detected=face_detected,
        face_center=face_center,
        face_landmarks=face_landmarks.tolist() if face_landmarks is not None else None,
        hands_detected=bool(hand_results.multi_hand_landmarks),
        hand_landmarks=hand_landmarks.tolist(),
        sequence_features=(
            sequence_features.tolist()
            if settings["active_model"] == "2" and temporal_model is not None
            else None
        ),
    )


@app.post("/api/predict_sequence")
@login_required
def predict_sequence():
    if not validate_csrf_token():
        return jsonify(error="Phiên yêu cầu đã hết hạn. Vui lòng tải lại trang."), 400
    if temporal_model is None:
        return jsonify(error="Mô hình chuỗi thời gian chưa được cài đặt."), 503
    if get_system_settings()["active_model"] != "2":
        return jsonify(error="Model 2 hiện không được chọn bởi quản trị viên."), 503
    if not request.is_json:
        return jsonify(error="Yêu cầu phải có nội dung JSON hợp lệ."), 400

    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify(error="Dữ liệu chuỗi ký hiệu không hợp lệ."), 400
    fallback_label = payload.get("fallback_label")
    sequence_data = payload.get("sequence")
    if (
        (fallback_label is not None and not isinstance(fallback_label, str))
        or not isinstance(sequence_data, list)
        or not 3 <= len(sequence_data) <= 120
    ):
        return jsonify(error="Chuỗi ký hiệu không hợp lệ hoặc quá dài."), 400

    try:
        sequence = np.asarray(sequence_data, dtype=np.float32)
    except (TypeError, ValueError, OverflowError):
        return jsonify(error="Đặc trưng chuỗi không hợp lệ."), 400
    if (
        sequence.shape != (len(sequence_data), FEATURE_COUNT)
        or not np.isfinite(sequence).all()
    ):
        return jsonify(error="Đặc trưng chuỗi không đúng schema hiện tại."), 400

    try:
        with inference_lock:
            label, confidence = temporal_model.predict_with_confidence(sequence)
    except ValueError:
        app.logger.exception("Lỗi schema khi phân loại chuỗi ký hiệu")
        return jsonify(error="Không thể phân tích chuỗi ký hiệu."), 400

    display_label = expression_handler.MAPPING.get(label, str(label))
    normalized_label = normalize_label(str(label))
    return jsonify(
        label=label,
        display_label=display_label,
        audio_url=(
            url_for(
                "audio_file",
                filename=AUDIO_FILES_BY_LABEL[normalized_label],
            )
            if normalized_label in AUDIO_FILES_BY_LABEL
            else None
        ),
        used_temporal_model=True,
        confidence=round(float(confidence), 4),
    )


@app.errorhandler(413)
def request_too_large(_error):
    return jsonify(error="Tệp tải lên vượt quá dung lượng cho phép 50 MB."), 413


@app.errorhandler(RateLimitExceeded)
def rate_limit_exceeded(_error):
    message = "Bạn thao tác quá nhanh. Vui lòng đợi ít phút rồi thử lại."
    if request.path.startswith("/api/"):
        return jsonify(error=message), 429
    return (
        render_template(
            "rate_limit.html",
            message=message,
        ),
        429,
    )


@app.after_request
def track_page_visits(response):
    if (
        request.method == "GET"
        and response.status_code == 200
        and request.endpoint in TRACKED_PAGE_ENDPOINTS
    ):
        record_page_visit(request.endpoint)
    return response


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=False, threaded=True)
