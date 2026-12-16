import re
from pathlib import Path
from urllib.parse import urlencode, urljoin

from typing import Literal

from fastapi import APIRouter, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from .scaling import scale_rows
from .grid import build_grid, parse_steps, steps_to_text
from .themes import THEMES, DEFAULT, theme_context

from . import photo_ai, photos, repo
from .page_fetch import MAX_IMAGE_BYTES, FetchError, fetch_image, fetch_page, strip_tracking
from .recipe_parse import parse_recipe

router = APIRouter()
templates = Jinja2Templates(
    directory=Path(__file__).parent / "templates",
    context_processors=[theme_context],
)

def _whole_number(text: str, label: str, minimum: int, maximum: int):
    # form boxes arrive as text: "" -> no value, "15" -> 15, anything else -> error
    text = text.strip()
    if not text:
        return None
    try:
        value = int(text)
    except ValueError:
        raise HTTPException(status_code=422, detail=f"{label} must be a whole number")
    if not minimum <= value <= maximum:
        raise HTTPException(
            status_code=422, detail=f"{label} must be between {minimum} and {maximum}"
        )
    return value


def _grid_data(grid_form, grid_steps, ing_step):
    # grid_form: "1" when the page's own form sent the grid fields (even if the box is
    #   empty, which means "no separate steps"); "" for any other kind of save
    # ing_step: one value per saved ingredient row, "" = not assigned
    if not grid_form:
        return {}
    steps = parse_steps(grid_steps)
    out = {"grid_steps": steps}
    if ing_step:
        nos = []
        for value in ing_step:
            value = value.strip()
            if not value:
                nos.append(None)
                continue
            if not value.isdigit():
                raise HTTPException(status_code=422, detail="Step choice must be a number")
            n = int(value)
            nos.append(n if 1 <= n <= len(steps) else None)  # unknown step: not assigned
        out["ingredient_steps"] = nos
    return out


def _data(title, ingredients, steps, source_url, notes, tags,
          servings, prep_minutes, cook_minutes, grid_form="", grid_steps="", ing_step=(),
          photo_token="", remove_photo="") -> dict:
    # turns raw form text into the dict that repo.py expects
    if not title.strip():
        raise HTTPException(status_code=422, detail="Title is required")
    return {
        "title": title.strip(),
        "ingredients": ingredients,
        "steps": steps,
        "source_url": source_url.strip() or None,  # empty box -> no value
        "notes": notes.strip() or None,
        "tags": tags.split(","),  # "a, b" -> ["a", " b"]; repo.py trims and lowercases
        "servings": _whole_number(servings, "Servings", 1, 1000),
        "prep_minutes": _whole_number(prep_minutes, "Prep time", 0, 10000),
        "cook_minutes": _whole_number(cook_minutes, "Cook time", 0, 10000),
        "photo_token": photo_token or None,
        "remove_photo": bool(remove_photo),
        **_grid_data(grid_form, grid_steps, ing_step),
    }


def _grid(recipe, servings=None):
    # the grid for a recipe that has separate steps; None means "show the plain layout"
    if not recipe["step_rows"]:
        return None
    lines = _lines(recipe, servings)
    rows = [
        {"position": row["position"], "step_no": row["step_no"], "text": line["text"]}
        for row, line in zip(recipe["ingredient_rows"], lines)
    ]
    return build_grid(rows, recipe["step_rows"])


def _lines(recipe, servings=None):
    # base = what the recipe was written for; target = what the person asked for
    base = recipe["servings"]
    target = servings or base
    if not base or not target:
        base = target = 1  # no original servings known: show the lines unchanged
    return scale_rows(recipe["ingredient_rows"], base, target)

def _first_sentence(notes: str | None) -> str | None:
    # only a real sentence: pasted nutrition tables and headings are not a description
    lines = (notes or "").strip().splitlines()
    match = re.match(r"(.{15,}?[.!?])(\s|$)", lines[0].strip()) if lines else None
    return match.group(1) if match else None


@router.get("/", response_class=HTMLResponse)
def home(request: Request, q: str = "", tag: list[str] = Query(default=[]), saved: bool = False,
         view: str = ""):
    view = view if view in repo.VIEWS else ""
    featured = None if saved or view else repo.featured_recipe()
    if featured:
        featured["description"] = _first_sentence(featured["notes"])
    used = [t for t in repo.list_tags() if t["recipes"]]
    return templates.TemplateResponse(
        request,
        "index.html",
        {
            "recipes": repo.list_recipes(q, tag, saved, view),
            "saved": saved,
            "view": view,
            "featured": featured,
            "total": repo.count_recipes(),
            "tags": sorted(used, key=lambda t: (-t["recipes"], t["name"])),  # most used first
            "q": q,
            "selected": tag,
        },
    )


@router.get("/partials/list", response_class=HTMLResponse)
def list_partial(request: Request, q: str = "", tag: list[str] = Query(default=[]), saved: bool = False,
                 view: str = ""):
    view = view if view in repo.VIEWS else ""
    response = templates.TemplateResponse(
        request, "_list.html",
        {"recipes": repo.list_recipes(q, tag, saved, view), "q": q, "selected": tag, "saved": saved, "view": view},
    )
    # keep the address bar in step (/?q=...&tag=...), so Back and reload keep the filters
    query = urlencode([("saved", 1)] * saved + [("view", view)] * bool(view) + [("q", q)] * bool(q) + [("tag", t) for t in tag])
    response.headers["HX-Replace-Url"] = f"/?{query}" if query else "/"
    return response


@router.post("/r/{recipe_id}/mark", response_class=HTMLResponse)
def set_mark(request: Request, recipe_id: int, mark: Literal["next", "made"] = Form(...), on: bool = Form(...)):
    recipe = repo.set_mark(recipe_id, mark, on)
    if recipe is None:
        raise HTTPException(status_code=404, detail="Recipe not found")
    if request.headers.get("HX-Request"):  # htmx swaps just the two buttons
        return templates.TemplateResponse(request, "_marks.html", {"r": recipe})
    return RedirectResponse(f"/r/{recipe_id}", status_code=303)


@router.post("/r/{recipe_id}/favorite", response_class=HTMLResponse)
def favorite(request: Request, recipe_id: int, saved: bool = Form(...)):
    # the form says which state it wants, so pressing twice cannot flip it back by accident
    recipe = repo.set_favorite(recipe_id, saved)
    if recipe is None:
        raise HTTPException(status_code=404, detail="Recipe not found")
    if request.headers.get("HX-Request"):  # htmx swaps just the bookmark
        return templates.TemplateResponse(request, "_bookmark.html", {"r": recipe})
    return RedirectResponse("/", status_code=303)  # the same button without JavaScript


def _ai_photo(title: str, ingredients: str, steps: str):
    """(photo, None) or (None, why not)."""
    try:
        photo = photos.store(photo_ai.generate(title, ingredients, steps), ai_generated=True)
    except photo_ai.PhotoError as problem:
        return None, str(problem)
    return photo, None if photo else "The AI service didn't send a picture."


def _import_photo(recipe: dict, page_url: str):
    """The page's own photo, or an AI one. Returns (photo, message)."""
    address = recipe.pop("image_url", "")
    if address:
        try:
            photo = photos.store(fetch_image(urljoin(page_url, address)))
            if photo:
                return photo, None
        except (FetchError, ValueError):
            pass  # fall back to an AI photo
    if not photo_ai.configured():
        return None, "Couldn't get a photo from that page."
    photo, problem = _ai_photo(recipe["title"], recipe["ingredients"], recipe["steps"])
    return photo, problem and f"Couldn't get a photo from that page. {problem}"


@router.post("/r/new/photo", response_class=HTMLResponse)
def another_photo(
    request: Request,
    title: str = Form(""),
    ingredients: str = Form(""),
    steps: str = Form(""),
    photo_token: str = Form(""),
):
    # keeps the current picture if a new one can't be made
    if title.strip():
        photo, message = _ai_photo(title, ingredients, steps)
    else:
        photo, message = None, "Add a title first, so the AI knows what to picture."
    return templates.TemplateResponse(request, "_photo.html", {
        "photo": photo or photos.info(photo_token), "photo_message": message,
        "can_generate": photo_ai.configured(),
    })


@router.post("/r/new/photo/upload", response_class=HTMLResponse)
def upload_photo(request: Request, photo: UploadFile = File(...), photo_token: str = Form("")):
    # the person's own screenshot or photo; held like any other until they press Save
    data = photo.file.read(MAX_IMAGE_BYTES + 1)
    stored, message = None, None
    if len(data) > MAX_IMAGE_BYTES:
        message = "That picture is too large (5 MB at most)."
    else:
        stored = photos.store(data)
        if stored is None:
            message = "That file isn't a JPEG, PNG or WEBP picture."
    return templates.TemplateResponse(request, "_photo.html", {
        "photo": stored or photos.info(photo_token), "photo_message": message,
        "can_generate": photo_ai.configured(),
    })


@router.get("/photo/{token}")
def photo_file(token: str):
    found = photos.read(token)
    if found is None:
        raise HTTPException(status_code=404, detail="Photo not found")
    # a token always means the same picture, so the browser may keep it
    return Response(found["data"], media_type=found["content_type"],
                    headers={"Cache-Control": "private, max-age=31536000, immutable"})


@router.post("/r/new/import", response_class=HTMLResponse)
def import_from_link(request: Request, url: str = Form("")):
    # fills the Add recipe form from a web page; nothing is saved until the person presses Save
    recipe, error, photo, photo_message = None, None, None, None
    try:
        final_url, page = fetch_page(url)
        recipe = parse_recipe(page)
        if recipe is None:
            error = "Couldn't read this page. Paste the recipe text instead."
        else:
            recipe["source_url"] = strip_tracking(final_url)
            photo, photo_message = _import_photo(recipe, final_url)
    except FetchError as problem:
        error = f"{problem} You can paste the recipe text instead."
    htmx = bool(request.headers.get("HX-Request"))
    return templates.TemplateResponse(
        request,
        "_import_result.html" if htmx else "form.html",
        {"r": recipe, "error": error, "imported": recipe is not None, "oob": htmx,
         "import_url": url, "all_tags": repo.list_tags(), "photo": photo,
         "photo_message": photo_message, "can_generate": photo_ai.configured()},
    )


# NOTE: /r/new must come BEFORE /r/{recipe_id}, or "new" would be read as an id
@router.get("/r/new", response_class=HTMLResponse)
def new_form(request: Request):
    return templates.TemplateResponse(
        request, "form.html",
        {"r": None, "all_tags": repo.list_tags(), "can_generate": photo_ai.configured()},
    )


@router.post("/r/new")
def create(
    title: str = Form(...),
    ingredients: str = Form(""),
    steps: str = Form(""),
    source_url: str = Form(""),
    notes: str = Form(""),
    tags: str = Form(""),
    servings: str = Form(""),
    prep_minutes: str = Form(""),
    cook_minutes: str = Form(""),
    grid_form: str = Form(""),
    grid_steps: str = Form(""),
    ing_step: list[str] = Form(default=[]),
    photo_token: str = Form(""),
    remove_photo: str = Form(""),
):
    data = _data(title, ingredients, steps, source_url, notes, tags,
                 servings, prep_minutes, cook_minutes, grid_form, grid_steps, ing_step,
                 photo_token, remove_photo)
    rid = repo.create_recipe(data)
    return RedirectResponse(f"/r/{rid}", status_code=303)


@router.get("/r/{recipe_id}", response_class=HTMLResponse)
def view_recipe(request: Request, recipe_id: int):
    recipe = repo.get_recipe(recipe_id)
    if recipe is None:
        raise HTTPException(status_code=404, detail="Recipe not found")
    return templates.TemplateResponse(
        request, "view.html",
        {"r": recipe, "lines": _lines(recipe), "grid": _grid(recipe),
         "photo": recipe["photo"] and photos.info(recipe["photo"])},
    )


@router.get("/r/{recipe_id}/ingredients", response_class=HTMLResponse)
def ingredients_partial(
    request: Request, recipe_id: int, servings: int = Query(ge=1, le=1000)
):
    # returns just the ingredient list (a fragment of HTML), for htmx to swap in
    recipe = repo.get_recipe(recipe_id)
    if recipe is None:
        raise HTTPException(status_code=404, detail="Recipe not found")
    return templates.TemplateResponse(
        request,
        "_ingredients_partial.html",
        {"lines": _lines(recipe, servings), "grid": _grid(recipe, servings)},
    )

@router.get("/r/{recipe_id}/edit", response_class=HTMLResponse)
def edit_form(request: Request, recipe_id: int):
    recipe = repo.get_recipe(recipe_id)
    if recipe is None:
        raise HTTPException(status_code=404, detail="Recipe not found")
    return templates.TemplateResponse(
        request,
        "form.html",
        {
            "r": recipe,
            "all_tags": repo.list_tags(),
            "photo": recipe["photo"] and photos.info(recipe["photo"]),
            "can_generate": photo_ai.configured(),
            "grid_steps_text": steps_to_text(recipe["step_rows"]),
        },
    )


@router.post("/r/{recipe_id}/edit")
def update(
    recipe_id: int,
    title: str = Form(...),
    ingredients: str = Form(""),
    steps: str = Form(""),
    source_url: str = Form(""),
    notes: str = Form(""),
    tags: str = Form(""),
    servings: str = Form(""),
    prep_minutes: str = Form(""),
    cook_minutes: str = Form(""),
    grid_form: str = Form(""),
    grid_steps: str = Form(""),
    ing_step: list[str] = Form(default=[]),
    photo_token: str = Form(""),
    remove_photo: str = Form(""),
):
    data = _data(title, ingredients, steps, source_url, notes, tags,
                 servings, prep_minutes, cook_minutes, grid_form, grid_steps, ing_step,
                 photo_token, remove_photo)
    if not repo.update_recipe(recipe_id, data):
        raise HTTPException(status_code=404, detail="Recipe not found")
    return RedirectResponse(f"/r/{recipe_id}", status_code=303)


@router.get("/r/{recipe_id}/delete", response_class=HTMLResponse)
def confirm_delete(request: Request, recipe_id: int):
    recipe = repo.get_recipe(recipe_id)
    if recipe is None:
        raise HTTPException(status_code=404, detail="Recipe not found")
    return templates.TemplateResponse(request, "confirm_delete.html", {"r": recipe})


@router.post("/r/{recipe_id}/delete")
def delete(recipe_id: int, confirm: str = Form("")):
    # The server asks for the typed word itself: a browser popup can be skipped
    # by a scanner or a script, this cannot (see the 2026-12-15 incident).
    if confirm.strip().lower() != "delete":
        raise HTTPException(status_code=400, detail='Type "delete" to confirm')
    if not repo.delete_recipe(recipe_id):
        raise HTTPException(status_code=404, detail="Recipe not found")
    return RedirectResponse("/", status_code=303)

@router.post("/theme")
def set_theme(theme: str = Form(...), next: str = Form("/")):
    if theme not in THEMES:
        raise HTTPException(status_code=400, detail="Unknown theme")
    # only go back to a page on this site, never to another website
    target = next if next.startswith("/") and not next.startswith("//") else "/"
    response = RedirectResponse(target, status_code=303)
    response.set_cookie("theme", theme, max_age=60 * 60 * 24 * 365, samesite="lax", httponly=True)
    return response