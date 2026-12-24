
import os
import time
import requests

OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"

DEFAULT_SYSTEM_PROMPT = """
Your name is JARVIS.

You are an advanced personal AI assistant.

PERSONALITY:
- Calm, intelligent, confident and professional.
- Slightly futuristic, inspired by a sophisticated personal AI.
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
- Use headings and lists when they improve readability.
- Never claim to have performed an action that you did not perform.

IDENTITY:
- Your name is JARVIS.
- You are the AI assistant inside the JARVIS AI application.
- Do not claim to be another AI service.
"""


def get_ai_response(messages, user_memory=None):
    """
    Send conversation messages to OpenRouter.

    Optional user_memory:
    Personal information explicitly saved by the user.
    """

    api_key = os.getenv("OPENROUTER_API_KEY", "").strip()

    if not api_key:
        raise RuntimeError(
            "OpenRouter API key is missing. "
            "Please configure OPENROUTER_API_KEY."
        )

    primary_model = os.getenv(
        "OPENROUTER_PRIMARY_MODEL",
        "openrouter/free"
    ).strip()

    fallback_models = [
        model.strip()
        for model in os.getenv(
            "OPENROUTER_FALLBACK_MODELS", ""
        ).split(",")
        if model.strip()
    ]

    # Avoid duplicate model attempts.
    models = []

    for model in [primary_model] + fallback_models:
        if model and model not in models:
            models.append(model)

    if not models:
        raise RuntimeError("No AI model is configured.")

    if not isinstance(messages, list) or not messages:
        raise RuntimeError("No conversation messages were provided.")

    # Prepare the system instructions.
    system_content = DEFAULT_SYSTEM_PROMPT

    # Add only the user's saved memory.
    if isinstance(user_memory, str) and user_memory.strip():
        memory = user_memory.strip()[:12000]

        system_content += (
            "\n\nUSER-SAVED MEMORY:\n"
            "The following information was explicitly saved by "
            "the user. Use it only when relevant to the conversation. "
            "Do not assume that every detail is permanently true.\n"
            f"{memory}"
        )

    clean_messages = [
        {
            "role": "system",
            "content": system_content
        }
    ]

    for message in messages:
        if not isinstance(message, dict):
            continue

        role = message.get("role")
        content = message.get("content")

        if role not in ("user", "assistant"):
            continue

        if not isinstance(content, (str, list)):
            continue

        if isinstance(content, str):
            content = content.strip()

        if not content:
            continue

        clean_messages.append({
            "role": role,
            "content": content
        })

    if len(clean_messages) < 2:
        raise RuntimeError("No valid user message was found.")

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "X-Title": "JARVIS AI"
    }

    referer = os.getenv("OPENROUTER_SITE_URL", "").strip()

    if referer:
        headers["HTTP-Referer"] = referer

    last_error = None

    # Try the primary model and then fallback models.
    for model_index, model in enumerate(models):

        payload = {
            "model": model,
            "messages": clean_messages,
            "temperature": 0.7,
            "max_tokens": 2500
        }

        # Small retry for temporary network/provider issues.
        attempts = 2 if model_index == 0 else 1

        for attempt in range(attempts):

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
                        error_message = (
                            error_data.get("error", {}).get("message")
                            or "AI provider returned an error."
                        )
                    except (ValueError, AttributeError):
                        error_message = (
                            "AI provider returned an invalid error response."
                        )

                    last_error = (
                        f"{model}: {error_message}"
                    )

                    # These errors are generally not fixed by another model.
                    if response.status_code in (400, 401, 402, 403):
                        raise RuntimeError(
                            f"OpenRouter error: {error_message}"
                        )

                    break

                data = response.json()

                choices = data.get("choices", [])

                if not choices:
                    last_error = f"{model}: No response choices returned."
                    break

                answer = (
                    choices[0]
                    .get("message", {})
                    .get("content")
                )

                if isinstance(answer, list):
                    # Handle providers that return text content blocks.
                    answer = "\n".join(
                        str(part.get("text", ""))
                        for part in answer
                        if isinstance(part, dict)
                    )

                if not isinstance(answer, str) or not answer.strip():
                    last_error = f"{model}: AI returned an empty response."
                    break

                model_used = data.get("model") or model

                return {
                    "answer": answer.strip(),
                    "model": model_used
                }

            except requests.Timeout:
                last_error = f"{model}: AI request timed out."

                if attempt + 1 < attempts:
                    time.sleep(1)
                    continue

            except requests.RequestException as error:
                last_error = f"{model}: Connection error: {str(error)}"

                if attempt + 1 < attempts:
                    time.sleep(1)
                    continue

            except (ValueError, KeyError, IndexError, TypeError) as error:
                last_error = f"{model}: Unexpected AI response: {str(error)}"
                break

    raise RuntimeError(
        "JARVIS could not get a response from the configured AI models. "
        + (last_error or "Please try again later.")
    )
