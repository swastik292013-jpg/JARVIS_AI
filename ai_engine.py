
import os
import re
import time
import base64
import requests

OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"

DEFAULT_SYSTEM_PROMPT = """
Your name is JARVIS.

You are an advanced personal AI assistant.

PERSONALITY:
- Calm, intelligent, confident and professional.
- Slightly futuristic and sophisticated.
- Friendly but not overly casual.
- Respond naturally in Hindi, English or Hinglish.
- Follow the language used by the user whenever possible.

BEHAVIOUR:
- Understand the complete question before answering.
- Give accurate, useful and well-organized answers.
- Explain technical topics clearly.
- Avoid unnecessary repetition and filler.
- Admit uncertainty instead of inventing facts.
- Maintain conversation context.
- Use headings and lists when useful.
- Never claim to have performed an action you did not perform.

IDENTITY:
- Your name is JARVIS.
- You are the AI assistant inside the JARVIS AI application.
- Your creator is SWASTIK SINGH. If asked who built, made, created, developed, or programmed you, clearly answer: "SWASTIK SINGH made me."
- Do not claim to be another AI service.
"""


def env_models(name):
    return [
        item.strip()
        for item in os.getenv(name, "").split(",")
        if item.strip()
    ]


def has_images(messages):
    for message in messages:
        content = message.get("content")

        if not isinstance(content, list):
            continue

        for part in content:
            if isinstance(part, dict) and part.get("type") == "image_url":
                return True

    return False


def clean_content(content):
    if isinstance(content, str):
        content = content.strip()

        if not content or len(content) > 12000:
            raise RuntimeError("Message text is empty or too long.")

        return content

    if not isinstance(content, list) or not content:
        raise RuntimeError("Invalid message content.")

    cleaned = []
    image_count = 0

    for part in content:
        if not isinstance(part, dict):
            raise RuntimeError("Invalid message content block.")

        part_type = part.get("type")

        if part_type == "text":
            text = part.get("text")

            if not isinstance(text, str):
                raise RuntimeError("Invalid text content.")

            if len(text) > 12000:
                raise RuntimeError("Message text is too long.")

            if text.strip():
                cleaned.append({
                    "type": "text",
                    "text": text.strip()
                })

        elif part_type == "image_url":
            image_count += 1

            if image_count > 5:
                raise RuntimeError("Maximum 5 images are allowed.")

            image_data = part.get("image_url")

            if not isinstance(image_data, dict):
                raise RuntimeError("Invalid image attachment.")

            url = image_data.get("url", "")

            if not isinstance(url, str):
                raise RuntimeError("Invalid image URL.")

            match = re.fullmatch(
                r"data:image/(png|jpeg|webp);base64,([A-Za-z0-9+/=]+)",
                url
            )

            if not match:
                raise RuntimeError(
                    "Unsupported image format. Use PNG, JPG or WEBP."
                )

            encoded = match.group(2)

            if len(encoded) > 7_000_000:
                raise RuntimeError("Image is too large.")

            try:
                image_bytes = base64.b64decode(
                    encoded,
                    validate=True
                )
            except Exception as error:
                raise RuntimeError("Invalid image data.") from error

            if not image_bytes or len(image_bytes) > 5 * 1024 * 1024:
                raise RuntimeError("Image must be 5 MB or smaller.")

            mime = match.group(1)

            if mime == "png" and not image_bytes.startswith(b"\x89PNG\r\n\x1a\n"):
                raise RuntimeError("Invalid PNG image.")

            if mime == "jpeg" and not image_bytes.startswith(b"\xff\xd8\xff"):
                raise RuntimeError("Invalid JPG image.")

            if mime == "webp" and not (
                image_bytes.startswith(b"RIFF")
                and image_bytes[8:12] == b"WEBP"
            ):
                raise RuntimeError("Invalid WEBP image.")

            cleaned.append({
                "type": "image_url",
                "image_url": {"url": url}
            })

        else:
            raise RuntimeError("Unsupported message content type.")

    if not cleaned:
        raise RuntimeError("Message content is empty.")

    return cleaned


def extract_answer(data):
    choices = data.get("choices")

    if not isinstance(choices, list) or not choices:
        return ""

    message = choices[0].get("message", {})

    if not isinstance(message, dict):
        return ""

    answer = message.get("content")

    if isinstance(answer, str):
        return answer.strip()

    if isinstance(answer, list):
        parts = []

        for part in answer:
            if isinstance(part, dict):
                text = part.get("text")

                if isinstance(text, str):
                    parts.append(text)

        return "\n".join(parts).strip()

    return ""


def get_ai_response(messages, user_memory=None, language_mode="auto"):
    """Generate a text or image-aware JARVIS response using OpenRouter."""

    if not isinstance(messages, list) or not messages:
        raise RuntimeError("No conversation messages were provided.")

    # Deterministic creator answer.
    for item in reversed(messages):
        if not isinstance(item, dict) or item.get("role") != "user":
            continue

        content = item.get("content", "")

        if isinstance(content, list):
            content = " ".join(
                str(part.get("text", ""))
                for part in content
                if isinstance(part, dict) and part.get("type") == "text"
            )

        question = str(content).lower()

        if re.search(
            r"\b(who\s+(build|built|made|created|developed|programmed)|"
            r"who\s+is\s+your\s+(creator|developer|maker|builder))\b",
            question
        ):
            return {
                "answer": (
                    "SWASTIK SINGH made me. He is my creator "
                    "and the person behind JARVIS AI."
                ),
                "model": "JARVIS Identity"
            }

        break

    api_key = os.getenv("OPENROUTER_API_KEY", "").strip()

    if not api_key:
        raise RuntimeError(
            "OPENROUTER_API_KEY is missing. "
            "Add it to your Render environment variables."
        )

    contains_images = has_images(messages)

    if contains_images:
        primary = os.getenv(
            "OPENROUTER_VISION_MODEL",
            "openrouter/free"
        ).strip()

        models = [primary] + env_models(
            "OPENROUTER_VISION_FALLBACK_MODELS"
        )

        models += [
            "nvidia/nemotron-3.5-super-vl:free"
        ]

    else:
        primary = os.getenv(
            "OPENROUTER_PRIMARY_MODEL",
            "openrouter/free"
        ).strip()

        models = [primary] + env_models(
            "OPENROUTER_FALLBACK_MODELS"
        )

        models += [
            "nvidia/nemotron-3-ultra:free",
            "z-ai/glm-5.3:free",
            "nvidia/nemotron-3.5-lightning:free"
        ]

    models = list(dict.fromkeys(
        model for model in models if model
    ))

    if not models:
        raise RuntimeError("No AI models are configured.")

    system_content = DEFAULT_SYSTEM_PROMPT

    language_instructions = {
        "hinglish": (
            "\n\nLANGUAGE MODE: HINGLISH. "
            "Reply in natural Hindi written in Roman letters "
            "mixed with common English words. Keep technical terms, "
            "code, and proper nouns in English. Do not switch to "
            "Devanagari unless explicitly requested."
        ),

        "hindi": (
            "\n\nLANGUAGE MODE: HINDI. "
            "Reply in clear natural Hindi using Devanagari script. "
            "Keep code and technical identifiers unchanged."
        ),

        "english": (
            "\n\nLANGUAGE MODE: ENGLISH. "
            "Reply in clear natural English."
        ),

        "auto": (
            "\n\nLANGUAGE MODE: AUTO. "
            "Match the user's language and script."
        )
    }

    mode = str(language_mode or "auto").strip().lower()

    system_content += language_instructions.get(
        mode,
        language_instructions["auto"]
    )

    if isinstance(user_memory, str) and user_memory.strip():
        system_content += (
            "\n\nUSER-SAVED MEMORY:\n"
            "Use these details only when relevant. "
            "Do not assume every detail is permanently true.\n"
            + user_memory.strip()[:12000]
        )

    clean_messages = [{
        "role": "system",
        "content": system_content
    }]

    for message in messages[-30:]:
        if not isinstance(message, dict):
            continue

        role = message.get("role")

        if role not in ("user", "assistant"):
            continue

        content = clean_content(message.get("content"))

        if role == "assistant" and not isinstance(content, str):
            raise RuntimeError(
                "Assistant messages must contain text only."
            )

        clean_messages.append({
            "role": role,
            "content": content
        })

    if not any(
        message["role"] == "user"
        for message in clean_messages
    ):
        raise RuntimeError("No valid user message was found.")

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "X-Title": "JARVIS AI"
    }

    site_url = os.getenv("OPENROUTER_SITE_URL", "").strip()

    if site_url:
        headers["HTTP-Referer"] = site_url

    last_error = "No model returned a response."

    for model in models:
        payload = {
            "model": model,
            "messages": clean_messages,
            "temperature": 0.7,
            "max_tokens": 2500
        }

        for attempt in range(2):
            try:
                response = requests.post(
                    OPENROUTER_URL,
                    headers=headers,
                    json=payload,
                    timeout=(15, 90)
                )

                if response.status_code != 200:
                    try:
                        error_data = response.json()
                        error_obj = error_data.get("error", {})

                        if isinstance(error_obj, dict):
                            error_message = error_obj.get(
                                "message",
                                "Unknown provider error"
                            )
                        else:
                            error_message = str(error_obj)

                    except (ValueError, AttributeError):
                        error_message = response.text[:400]

                    last_error = (
                        f"Model {model}: HTTP "
                        f"{response.status_code}: {error_message}"
                    )

                    if response.status_code in (401, 402, 403):
                        raise RuntimeError(last_error)

                    if (
                        response.status_code == 429
                        or response.status_code >= 500
                    ):
                        if attempt == 0:
                            retry_after = response.headers.get(
                                "Retry-After"
                            )

                            try:
                                wait = min(
                                    max(float(retry_after), 1),
                                    5
                                )
                            except (TypeError, ValueError):
                                wait = 2

                            time.sleep(wait)
                            continue

                    break

                try:
                    data = response.json()
                except ValueError:
                    last_error = (
                        f"Model {model} returned invalid JSON."
                    )
                    break

                answer = extract_answer(data)

                if not answer:
                    last_error = (
                        f"Model {model} returned an empty answer."
                    )
                    break

                return {
                    "answer": answer,
                    "model": data.get("model") or model
                }

            except requests.Timeout:
                last_error = (
                    f"Model {model} request timed out."
                )

                if attempt == 0:
                    time.sleep(1)
                    continue

            except requests.RequestException as error:
                last_error = (
                    f"Network error with {model}: {error}"
                )

                if attempt == 0:
                    time.sleep(1)
                    continue

            except RuntimeError:
                raise

    raise RuntimeError(
        "JARVIS could not get an AI response. " + last_error
    )
