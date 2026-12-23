# JARVIS AI

A Flask-based ChatGPT-style assistant website using OpenRouter for AI model access.

## Requirements
- Python 3.10+
- An OpenRouter API key

## Run locally (Windows)

1. Extract this folder.
2. Open Command Prompt in the `JARVIS_AI` folder.
3. Create and activate a virtual environment:

   ```bat
   py -m venv .venv
   .venv\\Scripts\\activate
   ```

4. Install dependencies:

   ```bat
   pip install -r requirements.txt
   ```

5. Copy `.env.example` to `.env` and add your OpenRouter API key and a long random `SECRET_KEY`.
6. Start the website:

   ```bat
   python app.py
   ```

7. Open http://127.0.0.1:5000

## Render deployment

- Build command: `pip install -r requirements.txt`
- Start command: `gunicorn app:app`
- Add `OPENROUTER_API_KEY`, `SECRET_KEY`, `OPENROUTER_PRIMARY_MODEL` and optional `OPENROUTER_FALLBACK_MODELS` as Render environment variables.

## Current scope

This starter version includes a responsive chat UI, OpenRouter connection, model configuration, request validation and browser-local chat history. Accounts, server-side persistent chat storage, file uploads, image understanding, voice and web search are not implemented yet.

Never commit `.env` or expose API keys in frontend JavaScript.
