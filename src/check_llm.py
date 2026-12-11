"""Check that your Gemini API key works and find the exact model ID to use.

Run from the project root with the virtual environment active:
    python src\\check_llm.py

Step 1: run it as is. It lists model IDs that can generate text.
Step 2: put one ID in your .env file as GEMINI_MODEL=... and run it again.
        It then sends one tiny test request and prints the reply.
"""
import os
import sys
from pathlib import Path

from dotenv import load_dotenv
from google import genai

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

api_key = os.environ.get("GEMINI_API_KEY", "").strip()
if not api_key:
    sys.exit("GEMINI_API_KEY was not found. Add a line GEMINI_API_KEY=your_key to the .env file "
             "in the project folder (no spaces, no quotes).")

client = genai.Client(api_key=api_key)
model = os.environ.get("GEMINI_MODEL", "").strip()

if not model:
    print("Models that can generate text (names containing 'flash' or 'gemma'):\n")
    try:
        found = 0
        for m in client.models.list():
            actions = m.supported_actions or []
            name = (m.name or "").replace("models/", "")
            if "generateContent" in actions and ("flash" in name or "gemma" in name):
                print(f"  {name}")
                found += 1
        print(f"\n{found} models listed.")
    except Exception as exc:
        sys.exit(f"Could not list models: {type(exc).__name__}: {str(exc)[:300]}")
    print("\nNext: copy one ID into .env as GEMINI_MODEL=<id>, then run this script again.")
else:
    print(f"Testing model: {model}")
    try:
        reply = client.models.generate_content(
            model=model, contents="Reply with the single word OK.")
        print("Reply:", (reply.text or "").strip())
        print("The API key and model both work.")
    except Exception as exc:
        message = str(exc)
        print(f"Request failed: {type(exc).__name__}")
        print(message[:400])
        if "404" in message or "NOT_FOUND" in message:
            print("\nHint: the model ID is wrong. Run the script without GEMINI_MODEL to see valid IDs.")
        elif "429" in message or "RESOURCE_EXHAUSTED" in message:
            print("\nHint: you hit a rate limit. Wait a minute, or choose a model with higher free limits.")
        elif "400" in message or "403" in message or "API key" in message:
            print("\nHint: check that the key in .env is correct and has no extra spaces or quotes.")
