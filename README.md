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


### Image generation
The Images workspace uses OpenRouter's dedicated Images API. Set `OPENROUTER_API_KEY` and optionally `OPENROUTER_IMAGE_MODEL` in Render Environment. Image generation is not included in the free text-model quota and may consume paid OpenRouter credits. Check the selected model's current price before use. The default model is `black-forest-labs/flux.2-klein-4b`; change it to an image model currently listed by OpenRouter if needed.


## Built-in tools in this version

- **Image search:** searches Openverse for up to 3 openly licensed images. Each result includes its creator, license and original source. Use the image's source page to download/save it; follow the license terms. This version does **not** generate AI images.
- **Web search:** uses DuckDuckGo HTML search results. Search availability and result layout may change.
- **File tools:** analyzes TXT, text-based PDF and DOCX files up to 8 MB. Scanned PDFs are not OCR processed.
- **Voice assistant:** uses the browser's built-in speech recognition and speech synthesis. Microphone permission and a supported browser (typically Chrome/Edge) are required.

### Notes
- Image results come from Openverse's openly licensed media catalogue. Results can be empty or temporarily unavailable due to provider rate limits.
- Chat history and projects remain in the user's browser local storage.
- Uploaded documents are processed in memory for the request and are not intentionally saved by this app.


## Latest fixes
- Image search now tries multiple Wikimedia Commons query formats and a second API path, returning thumbnail URLs and source/license metadata.
- Added a top-bar response-language selector: Hinglish (default), Auto, Hindi, and English. The selection is saved in the browser and sent with chat requests.
- When the search API returns no matching images, the Images page offers a direct link to Commons image results.
