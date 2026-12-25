import os
import re
import json
import base64
import binascii
from datetime import datetime, timezone
from functools import wraps
from io import BytesIO

import requests
from flask import Flask, jsonify, render_template, request, session
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from dotenv import load_dotenv

load_dotenv()

app = Flask(__name__)
app.config["SECRET_KEY"] = os.getenv("SECRET_KEY", "change-this-secret-before-production")
app.config["SQLALCHEMY_DATABASE_URI"] = os.getenv("DATABASE_URL", "sqlite:///jarvis.db").replace("postgres://", "postgresql://", 1)
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
app.config["MAX_CONTENT_LENGTH"] = 40 * 1024 * 1024
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["SESSION_COOKIE_SECURE"] = os.getenv("COOKIE_SECURE", "true").lower() == "true"

db = SQLAlchemy(app)


class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(80), nullable=False)
    email = db.Column(db.String(160), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    memory_text = db.Column(db.Text, default="")
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))


class Chat(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False, index=True)
    title = db.Column(db.String(180), default="New chat")
    messages_json = db.Column(db.Text, default="[]")
    updated_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc), index=True)

    @property
    def messages(self):
        try:
            value = json.loads(self.messages_json or "[]")
            return value if isinstance(value, list) else []
        except (ValueError, TypeError):
            return []


def current_user():
    uid = session.get("user_id")
    return db.session.get(User, uid) if uid else None


def login_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not current_user():
            return jsonify({"error": "Please log in to continue."}), 401
        return fn(*args, **kwargs)
    return wrapper


def error(message, status=400):
    return jsonify({"error": str(message)}), status


def safe_messages(raw):
    if not isinstance(raw, list) or not raw:
        raise ValueError("Send at least one message.")
    cleaned = []
    for item in raw[-30:]:
        if not isinstance(item, dict) or item.get("role") not in ("user", "assistant"):
            continue
        content = item.get("content", "")
        if isinstance(content, str):
            cleaned.append({"role": item["role"], "content": content[:16000]})
            continue
        if isinstance(content, list):
            parts = []
            for part in content:
                if not isinstance(part, dict):
                    continue
                if part.get("type") == "text":
                    parts.append({"type": "text", "text": str(part.get("text", ""))[:12000]})
                elif part.get("type") == "image_url" and item["role"] == "user":
                    image_url = part.get("image_url", {}).get("url", "") if isinstance(part.get("image_url"), dict) else ""
                    if not isinstance(image_url, str) or len(image_url) > 7_500_000:
                        raise ValueError("Image is too large or invalid.")
                    match = re.fullmatch(r"data:image/(png|jpeg|webp);base64,([A-Za-z0-9+/=]+)", image_url)
                    if not match:
                        raise ValueError("Only PNG, JPG and WEBP images are supported.")
                    try:
                        raw_bytes = base64.b64decode(match.group(2), validate=True)
                    except (binascii.Error, ValueError):
                        raise ValueError("Invalid image data.")
                    if len(raw_bytes) > 5 * 1024 * 1024:
                        raise ValueError("Each image must be 5 MB or smaller.")
                    parts.append({"type": "image_url", "image_url": {"url": image_url}})
            cleaned.append({"role": item["role"], "content": parts})
    if not cleaned or cleaned[-1]["role"] != "user":
        raise ValueError("The latest message must be from the user.")
    # Keep image payloads only in the latest user message; old images become text placeholders.
    for message in cleaned[:-1]:
        if isinstance(message.get("content"), list):
            new_parts = []
            for part in message["content"]:
                if part.get("type") == "image_url":
                    new_parts.append({"type": "text", "text": "[Earlier image attachment]"})
                else:
                    new_parts.append(part)
            message["content"] = new_parts
    return cleaned


def persistable(messages):
    result = []
    for message in messages:
        content = message.get("content", "")
        if isinstance(content, list):
            text_parts = []
            for part in content:
                if part.get("type") == "text":
                    text_parts.append(part.get("text", ""))
                elif part.get("type") == "image_url":
                    text_parts.append("[Image attachment]")
            content = "\n".join(text_parts)
        result.append({"role": message["role"], "content": str(content)[:16000]})
    return result


@app.get("/")
def home():
    return render_template("index.html")


@app.get("/api/health")
def health():
    return jsonify({"status": "ok", "app": "JARVIS AI", "time": datetime.now(timezone.utc).isoformat()})


@app.post("/api/auth/register")
def register():
    data = request.get_json(silent=True) or {}
    name = str(data.get("name", "")).strip()[:80]
    email = str(data.get("email", "")).strip().lower()[:160]
    password = str(data.get("password", ""))
    if len(name) < 2 or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        return error("Enter a valid name and email address.")
    if len(password) < 8:
        return error("Password must contain at least 8 characters.")
    if User.query.filter_by(email=email).first():
        return error("An account with this email already exists.", 409)
    user = User(name=name, email=email, password_hash=generate_password_hash(password))
    db.session.add(user)
    db.session.commit()
    session.clear()
    session["user_id"] = user.id
    return jsonify({"ok": True, "user": {"id": user.id, "name": user.name, "email": user.email}})


@app.post("/api/auth/login")
def login():
    data = request.get_json(silent=True) or {}
    email = str(data.get("email", "")).strip().lower()
    password = str(data.get("password", ""))
    user = User.query.filter_by(email=email).first()
    if not user or not check_password_hash(user.password_hash, password):
        return error("Incorrect email or password.", 401)
    session.clear()
    session["user_id"] = user.id
    return jsonify({"ok": True, "user": {"id": user.id, "name": user.name, "email": user.email}})


@app.get("/api/auth/me")
def me():
    user = current_user()
    if not user:
        return jsonify({"user": None})
    return jsonify({"user": {"id": user.id, "name": user.name, "email": user.email}})


@app.post("/api/auth/logout")
def logout():
    session.clear()
    return jsonify({"ok": True})


@app.put("/api/profile")
@login_required
def update_profile():
    user = current_user()
    data = request.get_json(silent=True) or {}
    name = str(data.get("name", "")).strip()[:80]
    if len(name) < 2:
        return error("Name must contain at least 2 characters.")
    user.name = name
    db.session.commit()
    return jsonify({"ok": True, "user": {"id": user.id, "name": user.name, "email": user.email}})


@app.get("/api/memory")
@login_required
def get_memory():
    return jsonify({"memory": current_user().memory_text or ""})


@app.put("/api/memory")
@login_required
def save_memory():
    data = request.get_json(silent=True) or {}
    current_user().memory_text = str(data.get("memory", ""))[:12000]
    db.session.commit()
    return jsonify({"ok": True})


@app.get("/api/chats")
@login_required
def list_chats():
    chats = Chat.query.filter_by(user_id=current_user().id).order_by(Chat.updated_at.desc()).all()
    return jsonify({"chats": [{"id": c.id, "title": c.title, "updated_at": c.updated_at.isoformat()} for c in chats]})


@app.post("/api/chats")
@login_required
def create_chat():
    chat = Chat(user_id=current_user().id, title="New chat", messages_json="[]")
    db.session.add(chat)
    db.session.commit()
    return jsonify({"chat": {"id": chat.id, "title": chat.title, "messages": []}})


@app.get("/api/chats/<int:chat_id>")
@login_required
def get_chat(chat_id):
    chat = Chat.query.filter_by(id=chat_id, user_id=current_user().id).first_or_404()
    return jsonify({"chat": {"id": chat.id, "title": chat.title, "messages": chat.messages}})


@app.delete("/api/chats/<int:chat_id>")
@login_required
def delete_chat(chat_id):
    chat = Chat.query.filter_by(id=chat_id, user_id=current_user().id).first_or_404()
    db.session.delete(chat)
    db.session.commit()
    return jsonify({"ok": True})


@app.post("/api/chat")
@login_required
def chat_endpoint():
    from ai_engine import get_ai_response
    data = request.get_json(silent=True) or {}
    try:
        messages = safe_messages(data.get("messages"))
    except ValueError as exc:
        return error(exc)
    chat_id = data.get("chat_id")
    chat = None
    if chat_id:
        try:
            chat = Chat.query.filter_by(id=int(chat_id), user_id=current_user().id).first()
        except (TypeError, ValueError):
            chat = None
    if chat is None:
        chat = Chat(user_id=current_user().id, title="New chat", messages_json="[]")
        db.session.add(chat)
        db.session.flush()
    try:
        answer = get_ai_response(messages, current_user().memory_text or "")
    except Exception as exc:
        db.session.rollback()
        return error(str(exc), 502)
    saved = persistable(messages)
    saved.append({"role": "assistant", "content": answer})
    chat.messages_json = json.dumps(saved, ensure_ascii=False)
    if chat.title == "New chat":
        first = saved[0].get("content", "") if saved else "New chat"
        if isinstance(first, list):
            first = " ".join(p.get("text", "") for p in first if isinstance(p, dict))
        chat.title = (str(first).strip().splitlines()[0][:64] or "New chat")
    chat.updated_at = datetime.now(timezone.utc)
    db.session.commit()
    return jsonify({"reply": answer, "chat_id": chat.id, "title": chat.title})


def openverse_search(query, page):
    response = requests.get("https://api.openverse.org/v1/images/", params={"q": query, "page": page, "page_size": 20}, timeout=20)
    response.raise_for_status()
    data = response.json()
    images = []
    for item in data.get("results", []):
        image_url = item.get("thumbnail") or item.get("url")
        if not image_url:
            continue
        images.append({"title": item.get("title") or "Untitled image", "url": item.get("url") or image_url,
                       "thumbnail": image_url, "source": item.get("foreign_landing_url") or item.get("url"),
                       "creator": item.get("creator") or "Unknown creator", "license": item.get("license") or "Unknown license",
                       "license_url": item.get("license_url") or ""})
    return images, bool(data.get("next")), "Openverse"


def wikimedia_search(query, page):
    params = {"action": "query", "format": "json", "formatversion": 2, "generator": "search",
              "gsrsearch": f"filetype:bitmap {query}", "gsrnamespace": 6, "gsrlimit": 20,
              "gsroffset": (page - 1) * 20, "prop": "imageinfo", "iiprop": "url|extmetadata", "iiurlwidth": 600}
    response = requests.get("https://commons.wikimedia.org/w/api.php", params=params,
                             headers={"User-Agent": "JARVISAI/1.0 (educational assistant)"}, timeout=20)
    response.raise_for_status()
    data = response.json()
    images = []
    for item in data.get("query", {}).get("pages", []):
        info = (item.get("imageinfo") or [{}])[0]
        meta = info.get("extmetadata") or {}
        def meta_value(key):
            return re.sub("<[^>]+>", "", str((meta.get(key) or {}).get("value", "")))
        thumb = info.get("thumburl") or info.get("url")
        if thumb:
            images.append({"title": item.get("title", "Wikimedia image"), "url": info.get("descriptionurl") or info.get("url"),
                           "thumbnail": thumb, "source": info.get("descriptionurl") or info.get("url"),
                           "creator": meta_value("Artist") or "Wikimedia contributor",
                           "license": meta_value("LicenseShortName") or "See source page", "license_url": meta_value("LicenseUrl")})
    return images, bool(data.get("continue")), "Wikimedia Commons"


@app.get("/api/images/search")
@login_required
def image_search():
    query = str(request.args.get("q", "")).strip()[:180]
    try:
        page = max(1, min(20, int(request.args.get("page", "1"))))
    except ValueError:
        page = 1
    if not query:
        return error("Enter an image search query.")
    try:
        images, has_more, provider = openverse_search(query, page)
        if not images:
            raise RuntimeError("No Openverse results")
    except Exception:
        try:
            images, has_more, provider = wikimedia_search(query, page)
        except Exception as exc:
            return error(f"Image search is temporarily unavailable: {exc}", 502)
    return jsonify({"images": images, "has_more": has_more, "page": page, "provider": provider})


@app.get("/api/search")
@login_required
def web_search():
    query = str(request.args.get("q", "")).strip()[:180]
    if not query:
        return error("Enter a search query.")
    try:
        from urllib.parse import quote_plus
        url = "https://html.duckduckgo.com/html/?q=" + quote_plus(query)
        response = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=20)
        response.raise_for_status()
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(response.text, "html.parser")
        results = []
        for node in soup.select(".result")[:10]:
            link = node.select_one("a.result__a")
            snippet = node.select_one(".result__snippet")
            if link and link.get("href"):
                results.append({"title": link.get_text(" ", strip=True), "url": link["href"],
                                "snippet": snippet.get_text(" ", strip=True) if snippet else ""})
        return jsonify({"results": results})
    except Exception as exc:
        return error(f"Web search failed: {exc}", 502)


@app.post("/api/files/analyze")
@login_required
def analyze_file():
    if "file" not in request.files:
        return error("Choose a file first.")
    file = request.files["file"]
    filename = secure_filename(file.filename or "")
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if ext not in {"txt", "pdf", "docx"}:
        return error("Supported formats: TXT, PDF and DOCX.")
    raw = file.read(8 * 1024 * 1024 + 1)
    if len(raw) > 8 * 1024 * 1024:
        return error("File must be 8 MB or smaller.")
    try:
        if ext == "txt":
            text_content = raw.decode("utf-8", errors="replace")
        elif ext == "pdf":
            from pypdf import PdfReader
            reader = PdfReader(BytesIO(raw))
            text_content = "\n".join(page.extract_text() or "" for page in reader.pages[:40])
        else:
            from docx import Document
            document = Document(BytesIO(raw))
            text_content = "\n".join(p.text for p in document.paragraphs)
        text_content = text_content.strip()[:30000]
        if not text_content:
            return error("No readable text was found in this file. Scanned PDFs need OCR.")
        return jsonify({"filename": filename, "text": text_content})
    except Exception as exc:
        return error(f"Could not read this file: {exc}")


@app.errorhandler(413)
def too_large(_):
    return jsonify({"error": "Request is too large. Reduce the file or image size."}), 413


with app.app_context():
    db.create_all()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", "5000")), debug=False)
