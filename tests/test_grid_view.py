import os
import re
from pathlib import Path

import psycopg
from conftest import make_recipe

MIGRATION = (
    Path(__file__).resolve().parent.parent / "db" / "migrations" / "005_recipe_steps.sql"
)

INGREDIENTS = (
    "1/2 cup butter\n1 cup sugar\n1 tsp vanilla\n1 tsp espresso powder\n"
    "2 eggs\n1/2 cup flour\n1/3 cup cocoa\n1/4 tsp baking soda\n1/4 tsp salt"
)
STEPS = (
    "prep: Butter and flour an 8x8 pan\n"
    "prep: Preheat oven to 350F\n"
    "Melt the butter\n"
    "Mix in sugar, vanilla and espresso\n"
    "Mix in eggs\n"
    "Fold in the dry ingredients\n"
    "Bake 30 to 40 minutes"
)
# the step each ingredient joins (step 3 = melt ... step 6 = fold in)
PICKS = ["3", "4", "4", "4", "5", "6", "6", "6", "6"]


def make_brownies(client, picks=PICKS):
    """Create through the form (as a person would), then pick the steps on the edit form."""
    form = {"title": "Brownies", "servings": "8", "ingredients": INGREDIENTS,
            "grid_form": "1", "grid_steps": STEPS}
    response = client.post("/r/new", data=form, follow_redirects=False)
    rid = int(response.headers["location"].split("/")[-1])
    save_picks(client, rid, picks)
    return rid


def save_picks(client, rid, picks):
    form = {"title": "Brownies", "servings": "8", "ingredients": INGREDIENTS,
            "grid_form": "1", "grid_steps": STEPS, "ing_step": picks}
    assert client.post(f"/r/{rid}/edit", data=form, follow_redirects=False).status_code == 303


def spans(html):
    return [int(n) for n in re.findall(r"grid-row: 1 / span (\d+)", html)]


def test_brownie_spans_on_the_page(client):
    rid = make_brownies(client)
    html = client.get(f"/r/{rid}").text
    assert spans(html) == [1, 4, 5, 9, 9]
    assert "Butter and flour an 8x8 pan" in html and "Preheat oven to 350F" in html


def test_recipe_without_steps_renders_as_before(client):
    rid = make_recipe(client, ingredients="2 cups flour", steps="mix well")
    html = client.get(f"/r/{rid}").text
    assert "grid-wide" not in html and "prep-lines" not in html
    assert '<ul class="ingredients">' in html
    assert "<h2>Steps</h2>" in html and "mix well" in html


def test_deleting_a_recipe_deletes_its_steps(client):
    rid = make_brownies(client)
    client.post(f"/r/{rid}/delete", data={"confirm": "delete"})
    with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
        assert conn.execute("SELECT count(*) FROM recipe_steps").fetchone()[0] == 0


def test_moving_an_ingredient_changes_the_spans(client):
    rid = make_brownies(client)
    save_picks(client, rid, ["4"] + PICKS[1:])  # butter now joins at the first mix
    html = client.get(f"/r/{rid}").text
    # "Melt the butter" now precedes every ingredient, so it is a prep line, not a column
    assert spans(html) == [4, 5, 9, 9]
    assert "Melt the butter" in html.split('class="grid-wide"')[0]


def test_scaling_doubles_amounts_in_the_grid(client):
    rid = make_brownies(client)
    html = client.get(f"/r/{rid}/ingredients?servings=16").text
    assert "grid-wide" in html
    assert "2 cups sugar" in html and "1 cup butter" in html


def test_steps_and_picks_survive_save_and_reload(client):
    rid = make_brownies(client)
    recipe = client.get(f"/recipes/{rid}").json()
    assert [(s["position"], s["is_prep"]) for s in recipe["step_rows"]] == [
        (1, True), (2, True), (3, False), (4, False), (5, False), (6, False), (7, False)
    ]
    assert [r["step_no"] for r in recipe["ingredient_rows"]] == [3, 4, 4, 4, 5, 6, 6, 6, 6]
    edit = client.get(f"/r/{rid}/edit").text
    assert "prep: Butter and flour an 8x8 pan" in edit
    assert edit.count('<option value="4" selected>') == 3


def test_json_save_keeps_steps_and_picks(client):
    rid = make_brownies(client)
    body = {"title": "Brownies v2", "ingredients": INGREDIENTS, "servings": 8}
    assert client.put(f"/recipes/{rid}", json=body).status_code == 200
    recipe = client.get(f"/recipes/{rid}").json()
    assert len(recipe["step_rows"]) == 7
    assert [r["step_no"] for r in recipe["ingredient_rows"]] == [3, 4, 4, 4, 5, 6, 6, 6, 6]


def test_emptying_the_steps_box_goes_back_to_the_plain_layout(client):
    rid = make_brownies(client)
    form = {"title": "Brownies", "ingredients": INGREDIENTS, "steps": "bake", "grid_form": "1", "grid_steps": ""}
    client.post(f"/r/{rid}/edit", data=form)
    html = client.get(f"/r/{rid}").text
    assert "grid-wide" not in html and "bake" in html


def test_bad_step_choice_is_refused(client):
    rid = make_brownies(client)
    form = {"title": "B", "ingredients": INGREDIENTS, "grid_form": "1", "grid_steps": STEPS, "ing_step": ["x"]}
    assert client.post(f"/r/{rid}/edit", data=form).status_code == 422


def test_migration_005_is_safe_to_run_twice(test_database):
    sql = MIGRATION.read_text()
    with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
        conn.execute(sql)
        conn.execute(sql)


FULL_STEPS = "Melt the butter in a saucepan over low heat, then remove it from the heat.\n\nBake at 350F for 30 to 40 minutes."


def test_grid_is_on_top_and_the_original_page_is_still_there(client):
    form = {"title": "Brownies", "servings": "8", "ingredients": INGREDIENTS, "steps": FULL_STEPS,
            "grid_form": "1", "grid_steps": STEPS, "ing_step": PICKS}
    rid = int(client.post("/r/new", data=form, follow_redirects=False).headers["location"].split("/")[-1])
    html = client.get(f"/r/{rid}").text
    # grid first, then the Ingredients section, then the full steps
    assert html.index("grid-wide") < html.index("<h2>Ingredients</h2>") < html.index("<h2>Steps</h2>")
    # the plain ingredient list and the full original steps are untouched
    # three places: the plain list, the wide grid and the stacked phone list
    assert html.count("1/2 cup butter") == 3 and '<ul class="ingredients">' in html
    assert "Melt the butter in a saucepan over low heat" in html
    # the grid headers are one action each, with the oven temperature and time on the bake column
    headers = re.findall(r'<div class="step" title="[^"]*" style="[^"]*">\s*(.*?)\s*</div>', html, re.S)
    assert headers == ["melt", "mix in", "mix in", "fold in", "bake 350\u00b0F 30 to 40 min"]


def test_scaling_updates_the_grid_and_the_plain_list(client):
    rid = make_brownies(client)
    html = client.get(f"/r/{rid}/ingredients?servings=16").text
    assert 'id="grid-view" hx-swap-oob="true"' in html
    assert html.count("1 cup butter") == 3  # doubled in the plain list, the wide grid and the phone list


def test_grid_recipe_with_no_free_text_steps_has_no_empty_steps_heading(client):
    rid = make_brownies(client)
    assert "<h2>Steps</h2>" not in client.get(f"/r/{rid}").text
