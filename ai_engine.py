import os
import requests

OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"


def get_ai_response(messages):
    api_key = os.getenv("OPENROUTER_API_KEY")
    if not api_key:
        raise RuntimeError("OpenRouter API key is missing.")

    primary_model = os.getenv("OPENROUTER_PRIMARY_MODEL", "openrouter/free")
    fallback_models = [
        model.strip()
        for model in os.getenv("OPENROUTER_FALLBACK_MODELS", "").split(",")
        if model.strip()
    ]

    system_prompt = {
        "role": "system",
        "content": (
            "Your name is JARVIS. You are an advanced, intelligent personal AI assistant. "
            "Communicate naturally, think carefully, understand conversation context, and "
            "provide accurate and helpful answers. Your personality is calm, confident, "
            "professional, and slightly futuristic. Use the user's language when possible. "
            "Admit uncertainty and never invent facts."
        )
    }

    payload = {
        "model": primary_model,
        "messages": [system_prompt] + messages,
        "temperature": 0.7,
        "max_tokens": 2000
    }

    if fallback_models:
        payload["models"] = fallback_models

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "X-Title": "JARVIS AI"
    }

    try:
        response = requests.post(
            OPENROUTER_URL,
            headers=headers,
            json=payload,
            timeout=90
        )

        if response.status_code != 200:
            try:
                error_data = response.json()
                message = error_data.get("error", {}).get(
                    "message", "AI provider error"
                )
            except ValueError:
                message = "AI provider returned an invalid response."
            raise RuntimeError(message)

        data = response.json()
        answer = data["choices"][0]["message"]["content"]
        model_used = data.get("model", primary_model)

        if not isinstance(answer, str) or not answer.strip():
            raise RuntimeError("AI returned an empty response.")

        return {"answer": answer.strip(), "model": model_used}

    except requests.Timeout:
        raise RuntimeError("AI took too long to respond.")
    except requests.RequestException:
        raise RuntimeError("Could not connect to the AI service.")
    except (KeyError, IndexError, TypeError, ValueError):
        raise RuntimeError("AI returned an unexpected response.")


