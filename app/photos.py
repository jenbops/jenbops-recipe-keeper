"""Store and read recipe photos."""
import secrets

from .db import get_conn

_SIGNATURES = ((b"\xff\xd8\xff", "image/jpeg"), (b"\x89PNG\r\n\x1a\n", "image/png"))


def image_type(data: bytes) -> str | None:
    """The type read from the file itself; a server's label is not trusted."""
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return next((kind for start, kind in _SIGNATURES if data.startswith(start)), None)


def store(data: bytes, ai_generated: bool = False) -> dict | None:
    """Hold a photo for a form that hasn't been saved. None if it isn't a picture."""
    kind = image_type(data)
    if not kind:
        return None
    token = secrets.token_urlsafe(18)
    with get_conn() as conn:
        conn.execute("DELETE FROM recipe_photos WHERE recipe_id IS NULL AND created_at < now() - interval '1 day'")
        conn.execute(
            "INSERT INTO recipe_photos (token, content_type, data, ai_generated) VALUES (%s, %s, %s, %s)",
            (token, kind, data, ai_generated),
        )
    return {"token": token, "ai_generated": ai_generated}


def info(token: str) -> dict | None:
    with get_conn() as conn:
        return conn.execute("SELECT token, ai_generated FROM recipe_photos WHERE token = %s", (token,)).fetchone()


def read(token: str) -> dict | None:
    with get_conn() as conn:
        return conn.execute("SELECT content_type, data FROM recipe_photos WHERE token = %s", (token,)).fetchone()
