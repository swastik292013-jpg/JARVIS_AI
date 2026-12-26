
import os
import io
import re
import json
import base64
import logging
import time

from datetime import datetime, timezone, timedelta
from functools import wraps

import requests

from dotenv import load_dotenv
from flask import Flask, render_template, request, jsonify, session
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import Index, make_url
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename

from ai_engine import get_ai_response


# =========================================================
# CONFIGURATION
# =========================================================

load_dotenv()
logging.basicConfig(level=logging.INFO)

app = Flask(__name__)

secret_key = os.getenv("SECRET_KEY")

if not secret_key:
    if os.getenv("RENDER"):
        raise RuntimeError("SECRET_KEY must be configured in Render.")

    secret_key = "local-development-secret-change-before-deployment"

app.config.update(
    SECRET_KEY=secret_key,
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.getenv(
        "COOKIE_SECURE",
        "true" if os.getenv("RENDER") else "false"
    ).lower() == "true",
    PERMANENT_SESSION_LIFETIME=timedelta(days=30),
    MAX_CONTENT_LENGTH=40 * 1024 * 1024,
    SQLALCHEMY_TRACK_MODIFICATIONS=False,
    SQLALCHEMY_ENGINE_OPTIONS={"pool_pre_ping": True},
)

database_url = os.getenv("DATABASE_URL", "").strip()

if database_url:
    if database_url.startswith("postgres://"):
        database_url = database_url.replace(
            "postgres://",
            "postgresql+psycopg://",
            1
        )

    elif database_url.startswith("postgresql://"):
        database_url = database_url.replace(
            "postgresql://",
            "postgresql+psycopg://",
            1
        )

    try:
        parsed_url = make_url(database_url)
    except Exception as error:
        raise RuntimeError(
            "DATABASE_URL is invalid. Check your Render PostgreSQL URL."
        ) from error

    if parsed_url.drivername not in (
        "postgresql+psycopg",
        "sqlite",
    ):
        raise RuntimeError(
            "Unsupported DATABASE_URL driver."
        )

    app.config["SQLALCHEMY_DATABASE_URI"] = database_url

else:
    if os.getenv("RENDER"):
        raise RuntimeError(
            "DATABASE_URL is missing. Add your Render PostgreSQL URL."
        )

    db_path = os.path.join(
        os.path.dirname(os.path.abspath(__file__)),
        "jarvis.db"
    )

    app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///" + db_path


db = SQLAlchemy(app)

limiter = Limiter(
    get_remote_address,
    app=app,
    default_limits=["60 per hour"],
    storage_uri=os.getenv("RATELIMIT_STORAGE_URI", "memory://"),
)


# =========================================================
# DATABASE MODELS
# =========================================================

class User(db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(80), nullable=False)
    email = db.Column(
        db.String(160),
        unique=True,
        nullable=False,
        index=True
    )
    password_hash = db.Column(db.String(255), nullable=False)
    memory_text = db.Column(db.Text, nullable=False, default="")

    created_at = db.Column(
        db.DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False
    )

    chats = db.relationship(
        "Chat",
        backref="owner",
        lazy=True,
        cascade="all, delete-orphan"
    )


class LoginEvent(db.Model):
    __tablename__ = "login_events"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    email = db.Column(db.String(160), nullable=False, index=True)
    logged_in_at = db.Column(db.DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False, index=True)


class Chat(db.Model):
    __tablename__ = "chats"

    id = db.Column(db.Integer, primary_key=True)

    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False
    )

    title = db.Column(
        db.String(180),
        nullable=False,
        default="New Chat"
    )

    messages_json = db.Column(
        db.Text,
        nullable=False,
        default="[]"
    )

    created_at = db.Column(
        db.DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False
    )

    updated_at = db.Column(
        db.DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False
    )


Index("ix_chats_user_updated", Chat.user_id, Chat.updated_at)

with app.app_context():
    db.create_all()


# =========================================================
# COMMON HELPERS
# =========================================================

def json_error(message, status=400):
    return jsonify({
        "success": False,
        "error": message
    }), status


def current_user():
    user_id = session.get("user_id")

    if not user_id:
        return None

    return db.session.get(User, user_id)


def user_data(user):
    return {
        "id": user.id,
        "name": user.name,
        "email": user.email
    }


def login_required(function):
    @wraps(function)
    def wrapper(*args, **kwargs):
        user = current_user()

        if not user:
            session.clear()
            return json_error(
                "Please log in to continue.",
                401
            )

        return function(*args, **kwargs)

    return wrapper


OWNER_EMAIL = "swastik292013@gmail.com"

def owner_required(function):
    @wraps(function)
    @login_required
    def wrapper(*args, **kwargs):
        user = current_user()
        if not user or user.email.lower() != OWNER_EMAIL:
            return json_error("Owner access only.", 403)
        return function(*args, **kwargs)
    return wrapper


def record_login(user):
    """Store login metadata only. Never store or expose submitted passwords."""
    db.session.add(LoginEvent(user_id=user.id, email=user.email))
    db.session.commit()


def safe_ai_response(messages, user_memory="", language_mode="auto"):
    try:
        result = get_ai_response(
            messages,
            user_memory=user_memory or "",
            language_mode=language_mode or "auto"
        )

    except Exception as error:
        app.logger.exception("AI engine failed")

        # Give a useful setup error for missing vision configuration.
        if "OPENROUTER_VISION_MODEL" in str(error):
            raise RuntimeError(str(error)) from error

        # Keep the provider's safe diagnostic text so the UI can distinguish
        # invalid credentials, exhausted limits, model errors and timeouts.
        raise RuntimeError(f"AI service error: {error}") from error

    if not isinstance(result, dict):
        raise RuntimeError("Invalid response from AI engine.")

    answer = result.get("answer")

    if not isinstance(answer, str) or not answer.strip():
        raise RuntimeError("AI returned an empty response.")

    return {
        "answer": answer.strip(),
        "model": str(result.get("model", "Unknown"))
    }


def get_chat_messages(chat):
    try:
        messages = json.loads(chat.messages_json or "[]")

        return messages if isinstance(messages, list) else []

    except (TypeError, ValueError):
        return []


def message_text(content):
    if isinstance(content, str):
        return content

    if isinstance(content, list):
        return "\n".join(
            part.get("text", "")
            for part in content
            if isinstance(part, dict)
            and part.get("type") == "text"
            and isinstance(part.get("text"), str)
        )

    return ""


def persistable_messages(messages):
    """
    Do not save Base64 image data in PostgreSQL.
    Save a small placeholder instead.
    """

    saved = []

    for message in messages:
        content = message.get("content")

        if isinstance(content, str):
            safe_content = content

        elif isinstance(content, list):
            safe_content = []

            for part in content:
                if not isinstance(part, dict):
                    continue

                if part.get("type") == "text":
                    safe_content.append({
                        "type": "text",
                        "text": str(part.get("text", ""))[:12000]
                    })

                elif part.get("type") == "image_url":
                    safe_content.append({
                        "type": "text",
                        "text": "[Image attachment. Image data is not stored in chat history.]"
                    })

        else:
            continue

        saved.append({
            "role": message["role"],
            "content": safe_content
        })

    return saved


# =========================================================
# MULTIMODAL MESSAGE VALIDATION
# =========================================================

def validate_chat_messages(messages):
    if not isinstance(messages, list) or not messages:
        raise ValueError("Please enter a message.")

    if len(messages) > 30:
        raise ValueError("Conversation history is too long.")

    clean_messages = []
    total_images = 0

    for message in messages:
        if not isinstance(message, dict):
            raise ValueError("Invalid message format.")

        role = message.get("role")
        content = message.get("content")

        if role not in ("user", "assistant"):
            raise ValueError("Invalid message role.")

        if isinstance(content, str):
            content = content.strip()

            if not content or len(content) > 12000:
                raise ValueError("Message length is invalid.")

            clean_content = content

        elif isinstance(content, list) and content:
            clean_content = []

            for part in content:
                if not isinstance(part, dict):
                    raise ValueError("Invalid message content block.")

                part_type = part.get("type")

                if part_type == "text":
                    text = part.get("text")

                    if not isinstance(text, str):
                        raise ValueError("Invalid text content.")

                    if len(text) > 12000:
                        raise ValueError("Message text is too long.")

                    if text.strip():
                        clean_content.append({
                            "type": "text",
                            "text": text.strip()
                        })

                elif part_type == "image_url":
                    if role != "user":
                        raise ValueError(
                            "Only user messages can contain images."
                        )

                    total_images += 1

                    if total_images > 5:
                        raise ValueError(
                            "Maximum 5 images are allowed."
                        )

                    image_obj = part.get("image_url")

                    if not isinstance(image_obj, dict):
                        raise ValueError("Invalid image attachment.")

                    url = image_obj.get("url", "")

                    if not isinstance(url, str):
                        raise ValueError("Invalid image data.")

                    match = re.fullmatch(
                        r"data:image/(png|jpeg|webp);base64,([A-Za-z0-9+/=]+)",
                        url
                    )

                    if not match:
                        raise ValueError(
                            "Only PNG, JPG and WEBP images are supported."
                        )

                    mime = match.group(1)
                    encoded = match.group(2)

                    if len(encoded) > 7_000_000:
                        raise ValueError("Image is too large.")

                    try:
                        image_bytes = base64.b64decode(
                            encoded,
                            validate=True
                        )
                    except Exception as error:
                        raise ValueError("Invalid image data.") from error

                    if (
                        not image_bytes
                        or len(image_bytes) > 5 * 1024 * 1024
                    ):
                        raise ValueError(
                            "Each image must be 5 MB or smaller."
                        )

                    if (
                        mime == "png"
                        and not image_bytes.startswith(
                            b"\x89PNG\r\n\x1a\n"
                        )
                    ):
                        raise ValueError("Invalid PNG image.")

                    if (
                        mime == "jpeg"
                        and not image_bytes.startswith(b"\xff\xd8\xff")
                    ):
                        raise ValueError("Invalid JPG image.")

                    if mime == "webp" and not (
                        image_bytes.startswith(b"RIFF")
                        and image_bytes[8:12] == b"WEBP"
                    ):
                        raise ValueError("Invalid WEBP image.")

                    clean_content.append({
                        "type": "image_url",
                        "image_url": {"url": url}
                    })

                else:
                    raise ValueError(
                        "Unsupported message content type."
                    )

            if not clean_content:
                raise ValueError("Message content is empty.")

        else:
            raise ValueError("Invalid message content.")

        clean_messages.append({
            "role": role,
            "content": clean_content
        })

    if clean_messages[-1]["role"] != "user":
        raise ValueError("Last message must be from the user.")

    return clean_messages


# =========================================================
# MAIN PAGE
# =========================================================

@app.route("/")
def home():
    return render_template("index.html")


# =========================================================
# AUTHENTICATION
# =========================================================

@app.route("/api/auth/register", methods=["POST"])
@limiter.limit("5 per hour")
def register():
    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return json_error("Invalid request.")

    name = str(data.get("name", "")).strip()
    email = str(data.get("email", "")).strip().lower()
    password = str(data.get("password", ""))

    if not name or len(name) > 80:
        return json_error("Enter a valid name.")

    if (
        not email
        or len(email) > 160
        or "@" not in email
        or "." not in email.split("@")[-1]
    ):
        return json_error("Enter a valid email address.")

    if len(password) < 8 or len(password) > 128:
        return json_error(
            "Password must be between 8 and 128 characters."
        )

    if User.query.filter_by(email=email).first():
        return json_error(
            "This email is already registered.",
            409
        )

    try:
        user = User(
            name=name,
            email=email,
            password_hash=generate_password_hash(password)
        )

        db.session.add(user)
        db.session.commit()

        session.clear()
        session["user_id"] = user.id
        session.permanent = True
        try:
            record_login(user)
        except Exception:
            db.session.rollback()
            app.logger.exception("Could not record registration login")

        return jsonify({
            "success": True,
            "message": "Account created successfully.",
            "user": user_data(user)
        }), 201

    except Exception:
        db.session.rollback()
        app.logger.exception("Registration error")

        return json_error(
            "Could not create your account.",
            500
        )


@app.route("/api/auth/login", methods=["POST"])
@limiter.limit("10 per minute")
def login():
    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return json_error("Invalid request.")

    email = str(data.get("email", "")).strip().lower()
    password = str(data.get("password", ""))

    user = User.query.filter_by(email=email).first()

    if not user or not check_password_hash(
        user.password_hash,
        password
    ):
        return json_error(
            "Incorrect email or password.",
            401
        )

    session.clear()
    session["user_id"] = user.id
    session.permanent = True
    try:
        record_login(user)
    except Exception:
        db.session.rollback()
        app.logger.exception("Could not record successful login")

    return jsonify({
        "success": True,
        "message": "Welcome back.",
        "user": user_data(user)
    })


@app.route("/api/auth/me", methods=["GET"])
def auth_me():
    user = current_user()

    if not user:
        return jsonify({
            "success": True,
            "logged_in": False
        })

    return jsonify({
        "success": True,
        "logged_in": True,
        "user": user_data(user)
    })


@app.route("/api/auth/logout", methods=["POST"])
def logout():
    session.clear()

    return jsonify({
        "success": True,
        "message": "Logged out successfully."
    })


# =========================================================
# OWNER ACCESS - PRIVATE ACCOUNT AND LOGIN AUDIT
# =========================================================

@app.route("/api/owner/records", methods=["GET"])
@owner_required
def owner_records():
    users = User.query.order_by(User.created_at.desc()).all()
    events = LoginEvent.query.order_by(LoginEvent.logged_in_at.desc()).all()
    counts = dict(
        db.session.query(Chat.user_id, db.func.count(Chat.id))
        .group_by(Chat.user_id).all()
    )
    return jsonify({
        "success": True,
        "users": [{
            "id": user.id,
            "name": user.name,
            "email": user.email,
            "created_at": user.created_at.isoformat() if user.created_at else None,
            "chat_count": int(counts.get(user.id, 0))
        } for user in users],
        "logins": [{
            "id": event.id,
            "user_id": event.user_id,
            "email": event.email,
            "logged_in_at": event.logged_in_at.isoformat() if event.logged_in_at else None
        } for event in events],
        "passwords": "Passwords are never collected or displayed. Only secure password hashes are stored."
    })


# =========================================================
# PROFILE
# =========================================================

@app.route("/api/profile", methods=["PUT"])
@login_required
def update_profile():
    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return json_error("Invalid request.")

    name = str(data.get("name", "")).strip()

    if len(name) < 2 or len(name) > 60:
        return json_error(
            "Name must be between 2 and 60 characters."
        )

    user = current_user()
    user.name = name

    try:
        db.session.commit()

        return jsonify({
            "success": True,
            "user": user_data(user)
        })

    except Exception:
        db.session.rollback()
        app.logger.exception("Profile update failed")

        return json_error(
            "Could not update profile.",
            500
        )


# =========================================================
# USER MEMORY
# =========================================================

@app.route("/api/memory", methods=["GET"])
@login_required
def get_memory():
    user = current_user()

    return jsonify({
        "success": True,
        "memory": user.memory_text or ""
    })


@app.route("/api/memory", methods=["PUT"])
@login_required
def save_memory():
    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return json_error("Invalid request.")

    memory = data.get("memory", "")

    if not isinstance(memory, str) or len(memory) > 12000:
        return json_error(
            "Memory must be text under 12000 characters."
        )

    user = current_user()

    try:
        user.memory_text = memory.strip()
        db.session.commit()

        return jsonify({
            "success": True,
            "message": "Memory saved successfully."
        })

    except Exception:
        db.session.rollback()
        app.logger.exception("Memory save error")

        return json_error(
            "Could not save memory.",
            500
        )


# =========================================================
# CHAT HISTORY
# =========================================================

@app.route("/api/chats", methods=["GET"])
@login_required
def get_chats():
    user = current_user()

    records = (
        Chat.query
        .filter_by(user_id=user.id)
        .order_by(Chat.updated_at.desc())
        .limit(100)
        .all()
    )

    chats = [
        {
            "id": chat.id,
            "title": chat.title,
            "created_at": chat.created_at.isoformat(),
            "updated_at": chat.updated_at.isoformat()
        }
        for chat in records
    ]

    return jsonify({
        "success": True,
        "chats": chats
    })


@app.route("/api/chats/<int:chat_id>", methods=["GET"])
@login_required
def get_chat(chat_id):
    user = current_user()

    chat = Chat.query.filter_by(
        id=chat_id,
        user_id=user.id
    ).first()

    if not chat:
        return json_error("Chat not found.", 404)

    messages = get_chat_messages(chat)

    return jsonify({
        "success": True,
        "id": chat.id,
        "title": chat.title,
        "messages": messages,
        "chat": {
            "id": chat.id,
            "title": chat.title,
            "messages": messages
        }
    })


@app.route("/api/chats/<int:chat_id>", methods=["DELETE"])
@login_required
def delete_chat(chat_id):
    user = current_user()

    chat = Chat.query.filter_by(
        id=chat_id,
        user_id=user.id
    ).first()

    if not chat:
        return json_error("Chat not found.", 404)

    try:
        db.session.delete(chat)
        db.session.commit()

        return jsonify({"success": True})

    except Exception:
        db.session.rollback()
        app.logger.exception("Chat deletion error")

        return json_error(
            "Could not delete chat.",
            500
        )


# =========================================================
# AI CHAT - TEXT + IMAGE SUPPORT
# =========================================================

@app.route("/api/chat", methods=["POST"])
@limiter.limit("15 per minute")
@login_required
def chat():
    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return json_error("Invalid request.")

    try:
        clean_messages = validate_chat_messages(
            data.get("messages")
        )
    except ValueError as error:
        return json_error(str(error))

    chat_id = data.get("chat_id")
    user = current_user()
    chat_record = None

    if chat_id is not None:
        try:
            chat_id = int(chat_id)
        except (ValueError, TypeError):
            return json_error("Invalid chat ID.")

        try:
            chat_record = Chat.query.filter_by(
                id=chat_id,
                user_id=user.id
            ).first()
        except Exception:
            db.session.rollback()
            app.logger.exception("Could not load requested chat record; continuing without history update")
            chat_record = None

        if not chat_record:
            # If the lookup failed because the database is temporarily unavailable,
            # continue as a new chat instead of failing the user's AI request.
            app.logger.warning("Requested chat %s was not found; creating a fresh chat record if possible", chat_id)

    try:
        result = safe_ai_response(
            clean_messages,
            user_memory=user.memory_text,
            language_mode=data.get("language_mode", "auto")
        )

        reply = result["answer"]

        # Save the conversation separately from generating the answer.
        # A database/history problem must not turn a valid AI answer into HTTP 500.
        saved_chat_id = chat_record.id if chat_record else None
        save_warning = None
        try:
            saved_messages = persistable_messages(clean_messages)
            saved_messages.append({"role": "assistant", "content": reply})

            if not chat_record:
                first_message = next(
                    (message_text(message["content"]) for message in clean_messages
                     if message["role"] == "user"),
                    "New Chat"
                )
                title = first_message.strip()[:70] or "Image Chat"
                chat_record = Chat(
                    user_id=user.id,
                    title=title,
                    messages_json=json.dumps(saved_messages, ensure_ascii=False)
                )
                db.session.add(chat_record)
            else:
                chat_record.messages_json = json.dumps(saved_messages, ensure_ascii=False)

            chat_record.updated_at = datetime.now(timezone.utc)
            db.session.commit()
            saved_chat_id = chat_record.id
        except Exception as save_error:
            db.session.rollback()
            app.logger.exception("Chat answer generated, but conversation could not be saved")
            save_warning = "Your answer was generated, but this conversation could not be saved. Check the Render database connection."

        response_data = {
            "success": True,
            "reply": reply,
            "model": result.get("model", "OpenRouter"),
            "chat_id": saved_chat_id
        }
        if save_warning:
            response_data["warning"] = save_warning
        return jsonify(response_data)

    except RuntimeError as error:
        db.session.rollback()
        app.logger.error("AI response error: %s", error)

        return json_error(str(error), 502)

    except Exception:
        db.session.rollback()
        app.logger.exception("Unexpected chat error")

        return json_error(
            "Something went wrong. Please try again.",
            500
        )


# =========================================================
# OPENVERSE IMAGE SEARCH
# =========================================================

_openverse_token = None
_openverse_token_expiry = 0


def get_openverse_token():
    global _openverse_token, _openverse_token_expiry

    client_id = os.getenv("OPENVERSE_CLIENT_ID", "").strip()
    client_secret = os.getenv("OPENVERSE_CLIENT_SECRET", "").strip()

    if not client_id or not client_secret:
        return None

    if _openverse_token and time.time() < _openverse_token_expiry:
        return _openverse_token

    response = requests.post(
        "https://api.openverse.org/v1/auth_tokens/token/",
        data={
            "grant_type": "client_credentials",
            "client_id": client_id,
            "client_secret": client_secret
        },
        timeout=15
    )

    response.raise_for_status()

    payload = response.json()

    _openverse_token = payload.get("access_token")

    expires_in = int(payload.get("expires_in", 3600))
    _openverse_token_expiry = time.time() + max(
        expires_in - 60,
        60
    )

    return _openverse_token


def search_wikimedia_images(query, page=1):
    """Search Commons files through two API shapes and return usable thumbnails."""
    headers = {
        "User-Agent": "JARVIS-AI/1.2 (image search; https://github.com/swastik292013-jpg/JARVIS_AI)"
    }
    offset = (page - 1) * 20
    normalized = re.sub(r"[\s_-]+", " ", query).strip()
    variants = [query, normalized]
    if " " in normalized:
        variants += [normalized.replace(" ", "-"), normalized.replace(" ", "")]
    variants = list(dict.fromkeys(x for x in variants if x))
    found = {}
    continuation = None
    last_error = None

    for term in variants:
        try:
            response = requests.get(
                "https://commons.wikimedia.org/w/api.php",
                params={
                    "action": "query", "format": "json", "formatversion": 2,
                    "generator": "search", "gsrsearch": term,
                    "gsrnamespace": 6, "gsrlimit": 20, "gsroffset": offset,
                    "gsrsort": "relevance", "prop": "imageinfo",
                    "iiprop": "url|extmetadata|mime", "iiurlwidth": 640,
                    "origin": "*"
                }, headers=headers, timeout=(8, 20)
            )
            response.raise_for_status()
            payload = response.json()
            pages = (payload.get("query") or {}).get("pages") or []
            if isinstance(pages, dict): pages = list(pages.values())
            for item in pages: found[item.get("title")] = item
            continuation = payload.get("continue") or continuation
            if len(found) >= 8: break
        except (requests.RequestException, ValueError, TypeError) as error:
            last_error = error

    # Independent list=search + imageinfo fallback for cases where generator search is empty.
    if not found:
        for term in variants:
            try:
                sr = requests.get(
                    "https://commons.wikimedia.org/w/api.php",
                    params={"action":"query", "format":"json", "formatversion":2,
                            "list":"search", "srnamespace":6, "srlimit":20,
                            "sroffset":offset, "srsearch":term, "origin":"*"},
                    headers=headers, timeout=(8,20)
                )
                sr.raise_for_status()
                hits=(sr.json().get("query") or {}).get("search") or []
                titles=[h.get("title") for h in hits if h.get("title")]
                if not titles: continue
                ir=requests.get(
                    "https://commons.wikimedia.org/w/api.php",
                    params={"action":"query", "format":"json", "formatversion":2,
                            "titles":"|".join(titles), "prop":"imageinfo",
                            "iiprop":"url|extmetadata|mime", "iiurlwidth":640, "origin":"*"},
                    headers=headers, timeout=(8,20)
                )
                ir.raise_for_status()
                pages=(ir.json().get("query") or {}).get("pages") or []
                if isinstance(pages,dict): pages=list(pages.values())
                for item in pages: found[item.get("title")]=item
                if found: break
            except (requests.RequestException, ValueError, TypeError) as error:
                last_error=error

    results=[]
    for item in found.values():
        infos=item.get("imageinfo") or []
        if not infos: continue
        info=infos[0]
        mime=(info.get("mime") or "").lower()
        if mime and not mime.startswith("image/"): continue
        thumb=info.get("thumburl") or info.get("url")
        original=info.get("url")
        if not thumb or not original: continue
        meta=info.get("extmetadata") or {}
        results.append({
            "title":item.get("title", "Wikimedia image"), "url":original,
            "thumbnail":thumb, "source":info.get("descriptionurl"),
            "creator":(meta.get("Artist") or {}).get("value", "Unknown creator"),
            "license":(meta.get("LicenseShortName") or {}).get("value", "See source"),
            "license_url":(meta.get("LicenseUrl") or {}).get("value", ""),
            "attribution":"Wikimedia Commons"
        })
    if not results and last_error: raise last_error
    return results[:20], bool(continuation) or len(results)>=20


@app.route("/api/images/search", methods=["GET"])
@limiter.limit("20 per minute")
def image_search():
    query = (request.args.get("q") or "").strip()
    try:
        page = max(1, int(request.args.get("page", 1)))
    except (TypeError, ValueError):
        page = 1
    if not query or len(query) > 180:
        return json_error("Enter a valid image search query.")
    if page > 100:
        return json_error("Page limit reached.")

    openverse_error = None
    try:
        headers = {"User-Agent": "JARVIS-AI/1.0"}
        try:
            token = get_openverse_token()
            if token:
                headers["Authorization"] = f"Bearer {token}"
        except requests.RequestException as token_error:
            app.logger.warning("Openverse token unavailable; trying public endpoint: %s", token_error)

        response = requests.get(
            "https://api.openverse.org/v1/images/",
            params={"q": query, "page": page, "page_size": 20, "mature": "false"},
            headers=headers, timeout=20
        )
        response.raise_for_status()
        payload = response.json()
        results = []
        for item in payload.get("results", []):
            image_url = item.get("url")
            if not image_url:
                continue
            results.append({
                "title": item.get("title") or "Untitled image",
                "url": image_url,
                "thumbnail": item.get("thumbnail") or image_url,
                "source": item.get("foreign_landing_url"),
                "creator": item.get("creator") or "Unknown creator",
                "license": item.get("license") or "See source",
                "license_url": item.get("license_url") or "",
                "attribution": item.get("attribution") or ""
            })
        if results:
            total = payload.get("result_count", 0)
            page_count = payload.get("page_count")
            return jsonify({"success": True, "query": query, "images": results, "page": page, "total": total, "has_more": page < page_count if isinstance(page_count, int) else total > page * 20, "provider": "Openverse"})
    except (requests.RequestException, ValueError, TypeError) as error:
        openverse_error = str(error)
        app.logger.warning("Openverse search failed; trying Wikimedia Commons: %s", error)

    try:
        results, has_more = search_wikimedia_images(query, page)
        return jsonify({"success": True, "query": query, "images": results, "page": page, "total": None, "has_more": has_more, "provider": "Wikimedia Commons"})
    except (requests.RequestException, ValueError, TypeError) as error:
        app.logger.exception("Both image providers failed. Openverse=%s Wikimedia=%s", openverse_error, error)
        return json_error("Image search providers are temporarily unavailable. Please try again later.", 502)


# =========================================================
# WEB SEARCH - DUCKDUCKGO
# =========================================================

@app.route("/api/search", methods=["GET"])
@limiter.limit("20 per minute")
def web_search():
    query = (request.args.get("q") or "").strip()

    if not query or len(query) > 250:
        return json_error("Enter a valid search query.")

    try:
        from bs4 import BeautifulSoup

        response = requests.get(
            "https://html.duckduckgo.com/html/",
            params={"q": query},
            headers={
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 Chrome/120.0 Safari/537.36"
                )
            },
            timeout=20
        )

        response.raise_for_status()

        soup = BeautifulSoup(
            response.text,
            "html.parser"
        )

        results = []

        for item in soup.select(".result")[:10]:
            link = item.select_one(".result__a")
            snippet = item.select_one(".result__snippet")

            if link and link.get("href"):
                results.append({
                    "title": link.get_text(" ", strip=True),
                    "url": link.get("href"),
                    "snippet": (
                        snippet.get_text(" ", strip=True)
                        if snippet else ""
                    )
                })

        return jsonify({
            "success": True,
            "results": results
        })

    except Exception:
        app.logger.exception("Web search failed")

        return json_error(
            "Web search is temporarily unavailable.",
            502
        )


# =========================================================
# DOCUMENT ANALYSIS - TXT / PDF / DOCX
# =========================================================

@app.route("/api/files/analyze", methods=["POST"])
@limiter.limit("8 per hour")
@login_required
def analyze_file():
    uploads = request.files.getlist("files")

    if not uploads:
        single = request.files.get("file")

        if single:
            uploads = [single]

    question = (
        request.form.get("question")
        or "Summarize this document and explain its key points."
    ).strip()

    uploads = [
        file for file in uploads
        if file and file.filename
    ]

    if not uploads:
        return json_error("Choose at least one document.")

    if len(uploads) > 5:
        return json_error(
            "Maximum 5 documents are allowed."
        )

    if len(question) > 2000:
        return json_error("Question is too long.")

    document_parts = []
    filenames = []

    try:
        for uploaded in uploads:
            original_name = uploaded.filename
            safe_name = secure_filename(original_name)

            extension = os.path.splitext(safe_name)[1].lower()

            if extension not in (".txt", ".pdf", ".docx"):
                return json_error(
                    "Supported formats: TXT, PDF and DOCX."
                )

            raw = uploaded.read(8 * 1024 * 1024 + 1)

            if len(raw) > 8 * 1024 * 1024:
                return json_error(
                    f"{original_name} exceeds the 8 MB file limit.",
                    413
                )

            if extension == ".txt":
                extracted = raw.decode(
                    "utf-8",
                    errors="replace"
                )

            elif extension == ".pdf":
                from pypdf import PdfReader

                reader = PdfReader(io.BytesIO(raw))

                extracted = "\n".join(
                    page.extract_text() or ""
                    for page in reader.pages[:30]
                )

            else:
                from docx import Document

                document = Document(io.BytesIO(raw))

                extracted = "\n".join(
                    paragraph.text
                    for paragraph in document.paragraphs
                )

            if not extracted.strip():
                return json_error(
                    f"No readable text found in {original_name}. "
                    "Scanned PDFs require OCR, which is not enabled."
                )

            document_parts.append(
                f"\n\nDOCUMENT: {safe_name}\n"
                f"{extracted[:12000]}"
            )

            filenames.append(safe_name)

        user = current_user()

        user_message = (
            f"User request: {question}\n\n"
            "Analyze the following uploaded documents and answer "
            "the user's request.\n"
            + "\n".join(document_parts)[:30000]
        )

        result = safe_ai_response(
            [{"role": "user", "content": user_message}],
            user_memory=user.memory_text
        )

        return jsonify({
            "success": True,
            "answer": result["answer"],
            "reply": result["answer"],
            "model": result["model"],
            "files": filenames
        })

    except RuntimeError as error:
        app.logger.error(
            "Document AI error: %s",
            error
        )

        return json_error(str(error), 502)

    except Exception:
        app.logger.exception("Document analysis failed")

        return json_error(
            "Could not read or analyze these documents.",
            500
        )


# =========================================================
# HEALTH CHECK
# =========================================================

@app.route("/api/health", methods=["GET"])
def health():
    return jsonify({
        "status": "online",
        "application": "JARVIS AI",
        "version": "2.2"
    })


# =========================================================
# ERROR HANDLERS
# =========================================================

@app.errorhandler(404)
def not_found(error):
    if request.path.startswith("/api/"):
        return json_error(
            "API endpoint not found.",
            404
        )

    return "Page not found.", 404


@app.errorhandler(413)
def file_too_large(error):
    return json_error(
        "Uploaded data exceeds the maximum allowed size.",
        413
    )


@app.errorhandler(429)
def too_many_requests(error):
    return json_error(
        "Too many requests. Please try again later.",
        429
    )


@app.errorhandler(500)
def internal_error(error):
    db.session.rollback()
    app.logger.exception("Internal server error")

    if request.path.startswith("/api/"):
        return json_error(
            "Internal server error.",
            500
        )

    return "Internal server error.", 500


# =========================================================
# START APPLICATION
# =========================================================

if __name__ == "__main__":
    app.run(
        host="0.0.0.0",
        port=int(os.environ.get("PORT", 5000)),
        debug=False
    )
