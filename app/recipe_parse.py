"""Read the Recipe structured data (JSON-LD) out of a web page. Pure functions: no network."""
import html
import json
import re
from html.parser import HTMLParser

from .cleanup import clean_ingredients, clean_steps_text

_DURATION = re.compile(
    r"^P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:\d+(?:\.\d+)?S)?)?$", re.I)
_TAG_BREAK = re.compile(r"<\s*(?:br\s*/?|/p|/li|/div|/h\d)\s*>", re.I)
_TAG = re.compile(r"<[^<>]*>")
# "2 and 1/4 cups" would be read as quantity 2 of "and 1/4 cups", which scales wrongly
_AND_FRACTION = re.compile(r"^(\d+) (?:and|&) (?=\d+/\d+|[½¼¾⅓⅔⅛])", re.M)
_MAX_DEPTH = 20


class _Scripts(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.blocks, self._current = [], None
        self.social_image = ""

    def handle_starttag(self, tag, attrs):
        if tag == "meta" and dict(attrs).get("property") == "og:image":
            self.social_image = self.social_image or (dict(attrs).get("content") or "").strip()
        kind = (dict(attrs).get("type") or "").split(";")[0].strip().lower()
        if tag == "script" and kind == "application/ld+json":
            self._current = []

    def handle_data(self, data):
        if self._current is not None:
            self._current.append(data)

    def handle_endtag(self, tag):
        if tag == "script" and self._current is not None:
            self.blocks.append("".join(self._current))
            self._current = None


def _find_recipe(node, depth=0):
    if depth > _MAX_DEPTH:
        return None
    if isinstance(node, dict):
        kinds = node.get("@type")
        kinds = kinds if isinstance(kinds, list) else [kinds]
        if "Recipe" in kinds:
            return node
        node = list(node.values())
    if isinstance(node, list):
        for item in node:
            found = _find_recipe(item, depth + 1)
            if found:
                return found
    return None


def _text_lines(value) -> list[str]:
    """Plain text lines from a string that may hold HTML tags and entities."""
    if not isinstance(value, str):
        return []
    value = _TAG.sub("", _TAG_BREAK.sub("\n", html.unescape(value)))
    return [" ".join(line.split()) for line in html.unescape(value).splitlines() if line.strip()]


def _one_line(value) -> str:
    return " ".join(_text_lines(value))


def _step_lines(node, depth=0) -> list[str]:
    if depth > _MAX_DEPTH:
        return []
    if isinstance(node, str):
        return _text_lines(node)
    if isinstance(node, list):
        return [line for item in node for line in _step_lines(item, depth + 1)]
    if not isinstance(node, dict):
        return []
    if "itemListElement" in node:  # a HowToSection: its name becomes a heading line
        inner = _step_lines(node["itemListElement"], depth + 1)
        name = _one_line(node.get("name")).rstrip(":")
        return ([f"{name}:"] if name and inner else []) + inner
    if "item" in node:  # a ListItem wrapping the step
        return _step_lines(node["item"], depth + 1)
    text = _one_line(node.get("text")) or _one_line(node.get("name"))
    return [text] if text else []


def minutes(value) -> int | None:
    """Minutes from an ISO 8601 duration such as PT1H30M; None if missing, zero or unreadable."""
    match = _DURATION.match(value.strip()) if isinstance(value, str) else None
    if not match:
        return None
    days, hours, mins = (int(part or 0) for part in match.groups())
    total = days * 1440 + hours * 60 + mins
    return total if 0 < total <= 10000 else None


def _servings(value) -> int | None:
    for item in value if isinstance(value, list) else [value]:
        found = re.search(r"\d+", str(item)) if isinstance(item, (str, int, float)) else None
        if found and 1 <= int(found.group()) <= 1000:
            return int(found.group())
    return None


def _image_url(value, depth=0) -> str:
    """The first picture address in a string, a list, or an ImageObject."""
    if depth > _MAX_DEPTH:
        return ""
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, list):
        return next(filter(None, (_image_url(v, depth + 1) for v in value)), "")
    if isinstance(value, dict):
        return _image_url(value.get("url") or value.get("contentUrl"), depth + 1)
    return ""


def parse_recipe(page: str) -> dict | None:
    """Return the fields for the Add recipe form, or None if the page has no usable Recipe data."""
    scripts = _Scripts()
    scripts.feed(page)
    for block in scripts.blocks:
        try:
            recipe = _find_recipe(json.loads(block.strip().rstrip(";"), strict=False))
        except (ValueError, RecursionError):
            continue
        if not recipe:
            continue
        listed = recipe.get("recipeIngredient") or recipe.get("ingredients") or []
        listed = listed if isinstance(listed, list) else [listed]
        ingredients = clean_ingredients("\n".join(filter(None, map(_one_line, listed))))[0]
        ingredients = _AND_FRACTION.sub(r"\1 ", ingredients)
        steps = clean_steps_text("\n".join(_step_lines(recipe.get("recipeInstructions"))))
        title = _one_line(recipe.get("name"))
        if not title or not (ingredients or steps):
            continue
        return {
            "title": title,
            "ingredients": ingredients,
            "steps": steps,
            "servings": _servings(recipe.get("recipeYield")),
            "prep_minutes": minutes(recipe.get("prepTime")),
            "cook_minutes": minutes(recipe.get("cookTime")),
            "image_url": _image_url(recipe.get("image")) or scripts.social_image,
        }
    return None
