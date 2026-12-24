
import os
import time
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
- Do not claim to be another AI service.
"""


def get_ai_response(messages, user_memory=None):
    """Generate a JARVIS response using OpenRouter."""

    api_key = os.getenv("OPENROUTER_API_KEY", "").strip()

    if not api_key:
        raise RuntimeError(
            "OPENROUTER_API_KEY is missing. "
            "Add it to your Render environment variables."
        )

    primary_model = os.getenv(
        "OPENROUTER_PRIMARY_MODEL",
        "openrouter/free"
    ).strip()

    fallback_models = [
        item.strip()
        for item in os.getenv(
            "OPENROUTER_FALLBACK_MODELS", ""
        ).split(",")
        if item.strip()
    ]

    models = list(dict.fromkeys(
        model for model in [primary_model] + fallback_models if model
    ))

    if not models:
        raise RuntimeError("No AI models are configured.")

    if not isinstance(messages, list) or not messages:
        raise RuntimeError("No conversation messages were provided.")

    system_content = DEFAULT_SYSTEM_PROMPT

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

    # Keep recent conversation context within reasonable limits.
    for message in messages[-30:]:
        if not isinstance(message, dict):
            continue

        role = message.get("role")
        content = message.get("content")

        if role not in ("user", "assistant"):
            continue

        if isinstance(content, str):
            content = content.strip()
            if not content:
                continue

        elif isinstance(content, list):
            if not content:
                continue

        else:
            continue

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

        # Retry temporary failures before moving to the next model.
        for attempt in range(2):

            try:
                response = requests.post(
                    OPENROUTER_URL,
                    headers=headers,
                    json=payload,
                    timeout=(15, 75)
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
                        error_message = response.text[:500]

                    last_error = (
                        f"Model {model} returned HTTP "
                        f"{response.status_code}: {error_message}"
                    )

                    # Authentication and account errors need configuration fixes.
                    if response.status_code in (400, 401, 402, 403):
                        raise RuntimeError(last_error)

                    # Retry rate limits and temporary server errors.
                    if response.status_code == 429 or response.status_code >= 500:
                        if attempt == 0:
                            retry_after = response.headers.get("Retry-After")
                            try:
                                wait = min(max(float(retry_after), 1), 5)
                            except (TypeError, ValueError):
                                wait = 2
                            time.sleep(wait)
                            continue

                    break

                try:
                    data = response.json()
                except ValueError:
                    last_error = f"Model {model} returned invalid JSON."
                    break

                choices = data.get("choices", [])

                if not choices or not isinstance(choices, list):
                    last_error = f"Model {model} returned no choices."
                    break

                message_data = choices[0].get("message", {})
                answer = message_data.get("content")

                if isinstance(answer, list):
                    text_parts = []

                    for part in answer:
                        if isinstance(part, dict):
                            text_value = part.get("text")
                            if isinstance(text_value, str):
                                text_parts.append(text_value)

                    answer = "\n".join(text_parts)

                if not isinstance(answer, str) or not answer.strip():
                    last_error = f"Model {model} returned an empty answer."
                    break

                return {
                    "answer": answer.strip(),
                    "model": data.get("model") or model
                }

            except requests.Timeout:
                last_error = f"Model {model} request timed out."

                if attempt == 0:
                    time.sleep(1)
                    continue

            except requests.RequestException as error:
                last_error = f"Network error with {model}: {error}"

                if attempt == 0:
                    time.sleep(1)
                    continue

            except RuntimeError:
                raise

            except (KeyError, IndexError, TypeError, AttributeError) as error:
                last_error = (
                    f"Unexpected response from {model}: {error}"
                )
                break

    raise RuntimeError(
        "JARVIS could not get an AI response. " + last_error
    )
