"""Make a picture of a dish with Cloudflare Workers AI. Sends only the recipe's title,
ingredients and steps. Off unless both settings are in .env."""
import base64
import json
import os
import urllib.error
import urllib.request

MODEL = "@cf/black-forest-labs/flux-1-schnell"
TIMEOUT = 60
_MAX_PROMPT = 2048


class PhotoError(Exception):
    """No picture could be made. The message is safe to show on screen."""


def _settings():
    return os.environ.get("CLOUDFLARE_ACCOUNT_ID", "").strip(), os.environ.get("CLOUDFLARE_AI_TOKEN", "").strip()


def configured() -> bool:
    return all(_settings())


def prompt_for(title: str, ingredients: str, steps: str) -> str:
    food = ", ".join(line.strip() for line in ingredients.splitlines() if line.strip())
    method = " ".join(steps.split())
    return (
        f"Realistic food photograph of the finished dish \"{title}\", plated on a kitchen table, "
        f"natural window light, no text, no people. Ingredients: {food[:900]}. Method: {method}"
    )[:_MAX_PROMPT]


def generate(title: str, ingredients: str, steps: str) -> bytes:
    """Return JPEG bytes. Raises PhotoError."""
    account, token = _settings()
    if not (account and token):
        raise PhotoError("AI photos aren't set up.")
    request = urllib.request.Request(
        f"https://api.cloudflare.com/client/v4/accounts/{account}/ai/run/{MODEL}",
        data=json.dumps({"prompt": prompt_for(title, ingredients, steps), "steps": 4}).encode(),
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            return base64.b64decode(json.load(response)["result"]["image"], validate=True)
    except urllib.error.HTTPError as error:
        if error.code in (401, 403):
            raise PhotoError("Cloudflare refused the AI token.")
        if error.code == 429:
            raise PhotoError("Today's free AI photo allowance is used up.")
        raise PhotoError(f"The AI service returned error {error.code}.")
    except (OSError, ValueError, KeyError, TypeError):
        raise PhotoError("The AI service didn't answer properly.")
