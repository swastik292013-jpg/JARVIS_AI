import os
from flask import Flask, render_template, request, jsonify
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from dotenv import load_dotenv

from ai_engine import get_ai_response, generate_image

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


@app.route("/api/images/generate", methods=["POST"])
@limiter.limit("5 per hour")
def image_generate():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"success": False, "error": "Invalid request. Please refresh and try again."}), 400

    prompt = data.get("prompt")
    aspect_ratio = data.get("aspect_ratio", "1:1")
    if not isinstance(prompt, str) or not prompt.strip():
        return jsonify({"success": False, "error": "Please describe the image you want."}), 400
    if len(prompt.strip()) > 3000:
        return jsonify({"success": False, "error": "Image description is too long (maximum 3000 characters)."}), 400

    try:
        result = generate_image(prompt.strip(), aspect_ratio)
        return jsonify({"success": True, **result})
    except RuntimeError as error:
        return jsonify({"success": False, "error": str(error)}), 502
    except Exception:
        app.logger.exception("Unexpected image generation error")
        return jsonify({"success": False, "error": "Image generation failed unexpectedly. Check Render Logs."}), 500


@app.route("/api/health")
def health():
    return jsonify({"status": "online", "application": "JARVIS AI"})


if __name__ == "__main__":
    app.run(
        host="0.0.0.0",
        port=int(os.environ.get("PORT", 5000)),
        debug=False
    )
