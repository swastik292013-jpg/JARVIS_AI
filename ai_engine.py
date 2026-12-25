"""OpenRouter-powered JARVIS response engine."""
import os
import requests

OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"

SYSTEM_PROMPT = """You are JARVIS, a capable, precise, polite AI assistant.
Answer the user's actual question directly. Use clear Markdown.
When writing code, provide complete runnable code in fenced code blocks with the language label.
For multi-file projects, clearly label each filename and include all required files.
Do not claim to have executed code, accessed devices, or changed external systems unless that actually happened.
If the user writes in Hindi or Hinglish, reply naturally in Hindi/Hinglish.
Keep answers concise unless the user asks for detail."""


def get_ai_response(messages, memory_text=""):
    api_key = os.getenv("OPENROUTER_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("OPENROUTER_API_KEY is missing. Add it in Render Environment Variables.")

    model = os.getenv("OPENROUTER_MODEL", "openrouter/free").strip() or "openrouter/free"
    system = SYSTEM_PROMPT
    if memory_text:
        system += "\n\nUser-provided memory/context (use only when relevant):\n" + memory_text[:6000]

    clean_messages = [{"role": "system", "content": system}]
    for item in messages[-30:]:
        role = item.get("role")
        content = item.get("content")
        if role not in ("user", "assistant") or content is None:
            continue
        clean_messages.append({"role": role, "content": content})

    payload = {
        "model": model,
        "messages": clean_messages,
        "temperature": 0.7,
        "max_tokens": int(os.getenv("OPENROUTER_MAX_TOKENS", "3500")),
    }
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "HTTP-Referer": os.getenv("APP_URL", "https://jarvis-ai-vm1b.onrender.com"),
        "X-Title": "JARVIS AI",
    }
    try:
        response = requests.post(OPENROUTER_URL, headers=headers, json=payload, timeout=90)
    except requests.RequestException as exc:
        raise RuntimeError(f"Could not connect to AI provider: {exc}") from exc

    if response.status_code != 200:
        try:
            detail = response.json().get("error", {}).get("message", response.text)
        except Exception:
            detail = response.text
        raise RuntimeError(f"AI provider returned {response.status_code}: {str(detail)[:500]}")

    data = response.json()
    choices = data.get("choices") or []
    if not choices:
        raise RuntimeError("AI provider returned an empty response. Try again.")
    content = choices[0].get("message", {}).get("content", "")
    if isinstance(content, list):
        content = "\n".join(part.get("text", "") for part in content if isinstance(part, dict))
    answer = str(content).strip()
    if not answer:
        raise RuntimeError("AI provider returned an empty message. Try again.")
    return answer
