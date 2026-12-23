import os
from flask import Flask, render_template, request, jsonify
import requests
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from dotenv import load_dotenv

from ai_engine import get_ai_response

load_dotenv()

app = Flask(__name__)
app.secret_key = os.getenv(
    "SECRET_KEY",
    "development-only-change-this-secret"
)

limiter = Limiter(
    get_remote_address,
    app=app,
    default_limits=["60 per hour"],
    storage_uri="memory://"
)


@app.route("/")
def home():
    return render_template("index.html")


@app.route("/api/chat", methods=["POST"])
@limiter.limit("15 per minute")
def chat():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "Invalid request."}), 400

    messages = data.get("messages")
    if not isinstance(messages, list) or not messages:
        return jsonify({"error": "Please enter a message."}), 400
    if len(messages) > 30:
        return jsonify({"error": "Too much conversation history."}), 400

    clean_messages = []
    for message in messages:
        if not isinstance(message, dict):
            return jsonify({"error": "Invalid message format."}), 400

        role = message.get("role")
        content = message.get("content")
        if role not in ("user", "assistant"):
            return jsonify({"error": "Invalid message role."}), 400
        if not isinstance(content, str):
            return jsonify({"error": "Invalid message content."}), 400

        content = content.strip()
        if not content or len(content) > 12000:
            return jsonify({"error": "Message length is invalid."}), 400

        clean_messages.append({"role": role, "content": content})

    if clean_messages[-1]["role"] != "user":
        return jsonify({"error": "Last message must be from the user."}), 400

    try:
        result = get_ai_response(clean_messages)
        return jsonify({
            "success": True,
            "reply": result["answer"],
            "model": result["model"]
        })
    except RuntimeError as error:
        return jsonify({"success": False, "error": str(error)}), 502
    except Exception:
        app.logger.exception("Unexpected chat error")
        return jsonify({
            "success": False,
            "error": "Something went wrong. Please try again."
        }), 500



@app.route("/api/images/search", methods=["GET"])
@limiter.limit("20 per minute")
def image_search():
    query = (request.args.get("q") or "").strip()
    if not query or len(query) > 180:
        return jsonify({"success": False, "error": "Enter a short image search."}), 400
    try:
        response = requests.get(
            "https://api.openverse.org/v1/images/",
            params={"q": query, "page_size": 3, "mature": "false"},
            headers={"User-Agent": "JARVIS-AI/1.0"},
            timeout=20
        )
        response.raise_for_status()
        payload = response.json()
        results = []
        for item in payload.get("results", [])[:3]:
            results.append({
                "title": item.get("title") or "Untitled image",
                "thumbnail": item.get("thumbnail") or item.get("url"),
                "url": item.get("url"),
                "source": item.get("foreign_landing_url"),
                "creator": item.get("creator") or "Unknown creator",
                "license": item.get("license") or "See source",
                "license_url": item.get("license_url") or "",
                "attribution": item.get("attribution") or ""
            })
        return jsonify({"success": True, "query": query, "images": results})
    except requests.RequestException:
        app.logger.exception("Image search provider error")
        return jsonify({"success": False, "error": "Image search is temporarily unavailable. Please try again."}), 502
    except ValueError:
        return jsonify({"success": False, "error": "Image search returned an invalid response."}), 502


@app.route("/api/search", methods=["GET"])
@limiter.limit("20 per minute")
def web_search():
    query = (request.args.get("q") or "").strip()
    if not query or len(query) > 250:
        return jsonify({"success": False, "error": "Enter a search query."}), 400
    try:
        from bs4 import BeautifulSoup
        response = requests.get(
            "https://html.duckduckgo.com/html/",
            params={"q": query},
            headers={"User-Agent": "Mozilla/5.0 (compatible; JARVISAI/1.0)"},
            timeout=20
        )
        response.raise_for_status()
        soup = BeautifulSoup(response.text, "html.parser")
        results = []
        for item in soup.select(".result")[:6]:
            link = item.select_one(".result__a")
            snippet = item.select_one(".result__snippet")
            if link and link.get("href"):
                results.append({"title": link.get_text(" ", strip=True),
                                "url": link.get("href"),
                                "snippet": snippet.get_text(" ", strip=True) if snippet else ""})
        return jsonify({"success": True, "results": results})
    except Exception:
        app.logger.exception("Web search failed")
        return jsonify({"success": False, "error": "Web search is temporarily unavailable."}), 502


@app.route("/api/files/analyze", methods=["POST"])
@limiter.limit("8 per hour")
def analyze_file():
    uploaded = request.files.get("file")
    question = (request.form.get("question") or "Summarize this document and explain its key points.").strip()
    if not uploaded or not uploaded.filename:
        return jsonify({"success": False, "error": "Choose a document first."}), 400
    filename = uploaded.filename.lower()
    if not filename.endswith((".txt", ".pdf", ".docx")):
        return jsonify({"success": False, "error": "Supported formats: TXT, PDF and DOCX."}), 400
    raw = uploaded.read(8 * 1024 * 1024 + 1)
    if len(raw) > 8 * 1024 * 1024:
        return jsonify({"success": False, "error": "File is larger than 8 MB."}), 413
    try:
        if filename.endswith(".txt"):
            extracted = raw.decode("utf-8", errors="replace")
        elif filename.endswith(".pdf"):
            from pypdf import PdfReader
            import io
            reader = PdfReader(io.BytesIO(raw))
            extracted = "\n".join(page.extract_text() or "" for page in reader.pages[:30])
        else:
            from docx import Document
            import io
            doc = Document(io.BytesIO(raw))
            extracted = "\n".join(p.text for p in doc.paragraphs)
        extracted = extracted[:18000]
        if not extracted.strip():
            return jsonify({"success": False, "error": "No readable text found. Scanned PDFs need OCR, which is not enabled."}), 400
        result = get_ai_response([
            {"role": "user", "content": f"User request: {question}\n\nDocument: {uploaded.filename}\n\nDocument text:\n{extracted}"}
        ])
        return jsonify({"success": True, "reply": result["answer"], "model": result["model"]})
    except RuntimeError as error:
        return jsonify({"success": False, "error": str(error)}), 502
    except Exception:
        app.logger.exception("File analysis failed")
        return jsonify({"success": False, "error": "Could not read or analyze this file."}), 500

@app.route("/api/health")
def health():
    return jsonify({"status": "online", "application": "JARVIS AI"})


if __name__ == "__main__":
    app.run(
        host="0.0.0.0",
        port=int(os.environ.get("PORT", 5000)),
        debug=False
    )
