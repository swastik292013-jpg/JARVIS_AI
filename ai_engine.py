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


def generate_image(prompt, aspect_ratio="1:1"):
    """Generate an image through OpenRouter's dedicated Images API."""
    api_key = os.getenv("OPENROUTER_API_KEY")
    if not api_key:
        raise RuntimeError("OpenRouter API key is missing. Add OPENROUTER_API_KEY in Render Environment.")

    model = os.getenv("OPENROUTER_IMAGE_MODEL", "black-forest-labs/flux.2-klein-4b")
    allowed_ratios = {"1:1", "16:9", "9:16", "4:3", "3:4"}
    if aspect_ratio not in allowed_ratios:
        aspect_ratio = "1:1"

    try:
        response = requests.post(
            "https://openrouter.ai/api/v1/images",
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
                "X-Title": "JARVIS AI"
            },
            json={"model": model, "prompt": prompt, "aspect_ratio": aspect_ratio, "n": 1},
            timeout=180
        )
        if not response.ok:
            try:
                payload = response.json()
                err = payload.get("error", {})
                message = err.get("message", "Image provider error") if isinstance(err, dict) else str(err)
            except ValueError:
                message = "Image provider returned an invalid response. Please check Render Logs."
            raise RuntimeError(f"Image generation failed ({response.status_code}): {message}")

        data = response.json()
        items = data.get("data") or []
        if not items:
            raise RuntimeError("The image provider returned no image. Try another image model.")
        item = items[0]
        image_url = item.get("url")
        if not image_url and item.get("b64_json"):
            media_type = item.get("media_type") or "image/png"
            image_url = f"data:{media_type};base64,{item['b64_json']}"
        if not image_url:
            raise RuntimeError("The image provider response did not contain an image URL or image data.")
        return {"image_url": image_url, "model": model, "cost": (data.get("usage") or {}).get("cost")}
    except requests.Timeout:
        raise RuntimeError("Image generation timed out. Please try again.")
    except requests.RequestException:
        raise RuntimeError("Could not connect to the image generation service.")
