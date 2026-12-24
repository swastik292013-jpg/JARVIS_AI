
import os
import io
import json
import logging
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

# Database configuration
database_url = os.getenv("DATABASE_URL", "").strip()

if database_url:
    if database_url.startswith("postgres://"):
        database_url = database_url.replace(
            "postgres://", "postgresql+psycopg://", 1
        )
    elif database_url.startswith("postgresql://"):
        database_url = database_url.replace(
            "postgresql://", "postgresql+psycopg://", 1
        )

    try:
        parsed_url = make_url(database_url)
    except Exception as error:
        raise RuntimeError(
            "DATABASE_URL is invalid. Check the Render PostgreSQL URL."
        ) from error

    if parsed_url.drivername not in (
        "postgresql+psycopg",
        "sqlite",
    ):
        raise RuntimeError(
            "Unsupported DATABASE_URL driver. Use Render PostgreSQL "
            "Internal Database URL."
        )

    app.config["SQLALCHEMY_DATABASE_URI"] = database_url

else:
    if os.getenv("RENDER"):
        raise RuntimeError(
            "DATABASE_URL is missing. Add your Render PostgreSQL "
            "Internal Database URL in Environment Variables."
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
    email = db.Column(db.String(160), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    memory_text = db.Column(db.Text, nullable=False, default="")

    created_at = db.Column(
        db.DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    chats = db.relationship(
        "Chat",
        backref="owner",
        lazy=True,
        cascade="all, delete-orphan",
    )


class Chat(db.Model):
    __tablename__ = "chats"

    id = db.Column(db.Integer, primary_key=True)

    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )

    title = db.Column(db.String(180), nullable=False, default="New Chat")
    messages_json = db.Column(db.Text, nullable=False, default="[]")

    created_at = db.Column(
        db.DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    updated_at = db.Column(
        db.DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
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
        "error": message,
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
        "email": user.email,
    }


def login_required(function):
    @wraps(function)
    def wrapper(*args, **kwargs):
        user = current_user()

        if not user:
            session.clear()
            return json_error("Please log in to continue.", 401)

        return function(*args, **kwargs)

    return wrapper


def safe_ai_response(messages, user_memory=""):
    try:
        result = get_ai_response(
            messages,
            user_memory=user_memory or "",
        )
    except Exception as error:
        app.logger.exception("AI engine failed")
        raise RuntimeError(
            "AI service is temporarily unavailable. Please try again."
        ) from error

    if not isinstance(result, dict):
        raise RuntimeError("Invalid response from AI engine.")

    answer = result.get("answer")

    if not answer:
        raise RuntimeError("AI returned an empty response.")

    return {
        "answer": str(answer),
        "model": str(result.get("model", "Unknown")),
    }


def get_chat_messages(chat):
    try:
        messages = json.loads(chat.messages_json or "[]")
        return messages if isinstance(messages, list) else []
    except (TypeError, ValueError):
        return []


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
        return json_error("This email is already registered.", 409)

    try:
        user = User(
            name=name,
            email=email,
            password_hash=generate_password_hash(password),
        )

        db.session.add(user)
        db.session.commit()

        session.clear()
        session["user_id"] = user.id
        session.permanent = True

        return jsonify({
            "success": True,
            "message": "Account created successfully.",
            "user": user_data(user),
        }), 201

    except Exception:
        db.session.rollback()
        app.logger.exception("Registration error")
        return json_error("Could not create your account.", 500)


@app.route("/api/auth/login", methods=["POST"])
@limiter.limit("10 per minute")
def login():
    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return json_error("Invalid request.")

    email = str(data.get("email", "")).strip().lower()
    password = str(data.get("password", ""))

    user = User.query.filter_by(email=email).first()

    if not user or not check_password_hash(user.password_hash, password):
        return json_error("Incorrect email or password.", 401)

    session.clear()
    session["user_id"] = user.id
    session.permanent = True

    return jsonify({
        "success": True,
        "message": "Welcome back.",
        "user": user_data(user),
    })


@app.route("/api/auth/me", methods=["GET"])
def auth_me():
    user = current_user()

    if not user:
        return jsonify({
            "success": True,
            "logged_in": False,
        })

    return jsonify({
        "success": True,
        "logged_in": True,
        "user": user_data(user),
    })


@app.route("/api/auth/logout", methods=["POST"])
def logout():
    session.clear()

    return jsonify({
        "success": True,
        "message": "Logged out successfully.",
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
        return json_error("Name must be between 2 and 60 characters.")

    user = current_user()
    user.name = name
    try:
        db.session.commit()
        return jsonify({"success": True, "user": user_data(user)})
    except Exception:
        db.session.rollback()
        app.logger.exception("Profile update failed")
        return json_error("Could not update profile.", 500)


# =========================================================
# USER MEMORY
# =========================================================

@app.route("/api/memory", methods=["GET"])
@login_required
def get_memory():
    user = current_user()

    return jsonify({
        "success": True,
        "memory": user.memory_text or "",
    })


@app.route("/api/memory", methods=["PUT"])
@login_required
def save_memory():
    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return json_error("Invalid request.")

    memory = data.get("memory", "")

    if not isinstance(memory, str) or len(memory) > 12000:
        return json_error("Memory must be text under 12000 characters.")

    user = current_user()

    try:
        user.memory_text = memory.strip()
        db.session.commit()

        return jsonify({
            "success": True,
            "message": "Memory saved successfully.",
        })

    except Exception:
        db.session.rollback()
        app.logger.exception("Memory save error")
        return json_error("Could not save memory.", 500)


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
            "updated_at": chat.updated_at.isoformat(),
        }
        for chat in records
    ]

    return jsonify({
        "success": True,
        "chats": chats,
    })


@app.route("/api/chats/<int:chat_id>", methods=["GET"])
@login_required
def get_chat(chat_id):
    user = current_user()

    chat = Chat.query.filter_by(
        id=chat_id,
        user_id=user.id,
    ).first()

    if not chat:
        return json_error("Chat not found.", 404)

    messages = get_chat_messages(chat)

    # Include both formats for frontend compatibility.
    return jsonify({
        "success": True,
        "id": chat.id,
        "title": chat.title,
        "messages": messages,
        "chat": {
            "id": chat.id,
            "title": chat.title,
            "messages": messages,
        },
    })


@app.route("/api/chats/<int:chat_id>", methods=["DELETE"])
@login_required
def delete_chat(chat_id):
    user = current_user()

    chat = Chat.query.filter_by(
        id=chat_id,
        user_id=user.id,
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
        return json_error("Could not delete chat.", 500)


# =========================================================
# AI CHAT
# =========================================================

@app.route("/api/chat", methods=["POST"])
@limiter.limit("15 per minute")
@login_required
def chat():
    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return json_error("Invalid request.")

    messages = data.get("messages")
    chat_id = data.get("chat_id")

    if not isinstance(messages, list) or not messages:
        return json_error("Please enter a message.")

    if len(messages) > 30:
        return json_error("Conversation history is too long.")

    clean_messages = []

    for message in messages:
        if not isinstance(message, dict):
            return json_error("Invalid message format.")

        role = message.get("role")
        content = message.get("content")

        if role not in ("user", "assistant"):
            return json_error("Invalid message role.")

        if not isinstance(content, str):
            return json_error("Invalid message content.")

        content = content.strip()

        if not content or len(content) > 12000:
            return json_error("Message length is invalid.")

        clean_messages.append({
            "role": role,
            "content": content,
        })

    if clean_messages[-1]["role"] != "user":
        return json_error("Last message must be from the user.")

    user = current_user()
    chat_record = None

    if chat_id is not None:
        try:
            chat_id = int(chat_id)
        except (ValueError, TypeError):
            return json_error("Invalid chat ID.")

        chat_record = Chat.query.filter_by(
            id=chat_id,
            user_id=user.id,
        ).first()

        if not chat_record:
            return json_error("Chat not found.", 404)

    try:
        result = safe_ai_response(
            clean_messages,
            user_memory=user.memory_text,
        )

        reply = result["answer"]

        saved_messages = clean_messages + [{
            "role": "assistant",
            "content": reply,
        }]

        if not chat_record:
            first_message = next(
                (
                    message["content"]
                    for message in clean_messages
                    if message["role"] == "user"
                ),
                "New Chat",
            )

            chat_record = Chat(
                user_id=user.id,
                title=first_message[:70],
                messages_json=json.dumps(
                    saved_messages,
                    ensure_ascii=False,
                ),
            )

            db.session.add(chat_record)

        else:
            chat_record.messages_json = json.dumps(
                saved_messages,
                ensure_ascii=False,
            )

        chat_record.updated_at = datetime.now(timezone.utc)
        db.session.commit()

        return jsonify({
            "success": True,
            "reply": reply,
            "model": result["model"],
            "chat_id": chat_record.id,
        })

    except RuntimeError as error:
        db.session.rollback()
        app.logger.error("AI response error: %s", error)
        return json_error(str(error), 502)

    except Exception:
        db.session.rollback()
        app.logger.exception("Unexpected chat error")
        return json_error(
            "Something went wrong. Please try again.",
            500,
        )


# =========================================================
# IMAGE SEARCH - OPENVERSE
# =========================================================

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

    try:
        response = requests.get(
            "https://api.openverse.org/v1/images/",
            params={
                "q": query,
                "page": page,
                "page_size": 20,
                "mature": "false",
            },
            headers={"User-Agent": "JARVIS-AI/1.0"},
            timeout=20,
        )

        response.raise_for_status()
        payload = response.json()

        results = []

        for item in payload.get("results", []):
            image_url = item.get("url")
            thumbnail = item.get("thumbnail") or image_url

            if not image_url:
                continue

            results.append({
                "title": item.get("title") or "Untitled image",
                "url": image_url,
                "thumbnail": thumbnail,
                "source": item.get("foreign_landing_url"),
                "creator": item.get("creator") or "Unknown creator",
                "license": item.get("license") or "See source",
                "license_url": item.get("license_url") or "",
                "attribution": item.get("attribution") or "",
            })

        total = payload.get("result_count", 0)

        return jsonify({
            "success": True,
            "query": query,
            "images": results,
            "page": page,
            "total": total,
            "has_more": total > page * 20,
        })

    except requests.RequestException:
        app.logger.exception("Openverse request failed")
        return json_error(
            "Image search is temporarily unavailable.",
            502,
        )

    except ValueError:
        return json_error(
            "Image search returned an invalid response.",
            502,
        )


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
                "User-Agent": "Mozilla/5.0 (compatible; JARVISAI/1.0)"
            },
            timeout=20,
        )

        response.raise_for_status()
        soup = BeautifulSoup(response.text, "html.parser")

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
                    ),
                })

        return jsonify({
            "success": True,
            "results": results,
        })

    except Exception:
        app.logger.exception("Web search failed")
        return json_error(
            "Web search is temporarily unavailable.",
            502,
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
        return json_error("Maximum 5 documents are allowed.")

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
                    413,
                )

            if extension == ".txt":
                extracted = raw.decode(
                    "utf-8",
                    errors="replace",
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
                f"\n\nDOCUMENT: {safe_name}\n{extracted[:12000]}"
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
            user_memory=user.memory_text,
        )

        return jsonify({
            "success": True,
            "answer": result["answer"],
            "reply": result["answer"],
            "model": result["model"],
            "files": filenames,
        })

    except RuntimeError as error:
        app.logger.error("Document AI error: %s", error)
        return json_error(str(error), 502)

    except Exception:
        app.logger.exception("Document analysis failed")
        return json_error(
            "Could not read or analyze these documents.",
            500,
        )


# =========================================================
# HEALTH CHECK
# =========================================================

@app.route("/api/health", methods=["GET"])
def health():
    return jsonify({
        "status": "online",
        "application": "JARVIS AI",
        "version": "2.1",
    })


# =========================================================
# ERROR HANDLERS
# =========================================================

@app.errorhandler(404)
def not_found(error):
    if request.path.startswith("/api/"):
        return json_error("API endpoint not found.", 404)

    return "Page not found.", 404


@app.errorhandler(413)
def file_too_large(error):
    return json_error(
        "Uploaded data exceeds the maximum allowed size.",
        413,
    )


@app.errorhandler(429)
def too_many_requests(error):
    return json_error(
        "Too many requests. Please try again later.",
        429,
    )


@app.errorhandler(500)
def internal_error(error):
    db.session.rollback()
    app.logger.exception("Internal server error")

    if request.path.startswith("/api/"):
        return json_error("Internal server error.", 500)

    return "Internal server error.", 500


# =========================================================
# START APPLICATION
# =========================================================

if __name__ == "__main__":
    app.run(
        host="0.0.0.0",
        port=int(os.environ.get("PORT", 5000)),
        debug=False,
    )
