from pathlib import Path

THEMES = {
    "copper": "Copper & Teal",
    "sage": "Sage & Pearl",
    "navy": "Navy & Gold",
    "orchard": "Orchard",
    "raspberry": "Raspberry",
    "pearl": "Pearl",
}
DEFAULT = "copper"

# Changes whenever a stylesheet changes, so browsers fetch the new file instead of
# showing a cached old one: the pages link to /static/app.css?v=<this>
_STATIC = Path(__file__).parent / "static"
ASSET_VERSION = str(
    max(int((_STATIC / name).stat().st_mtime) for name in ("app.css", "themes.css"))
)


def theme_from_request(request) -> str:
    """The saved theme, or the default if the cookie is missing or not on the list."""
    value = request.cookies.get("theme", DEFAULT)
    return value if value in THEMES else DEFAULT


def theme_context(request) -> dict:
    """Extra values every template can use."""
    return {"theme": theme_from_request(request), "themes": THEMES, "asset_v": ASSET_VERSION}