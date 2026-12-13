import json
from pathlib import Path

import pytest

from app.ingredients import parse_ingredients
from app.recipe_parse import minutes, parse_recipe

FIXTURES = Path(__file__).parent / "fixtures"


def page(data) -> str:
    return f'<html><script type="application/ld+json">{json.dumps(data)}</script></html>'


def recipe(**extra):
    return {"@type": "Recipe", "name": "Toast", "recipeIngredient": ["2 slices bread"],
            "recipeInstructions": "Toast the bread.", **extra}


def test_colcannon_fixture():
    r = parse_recipe((FIXTURES / "colcannon.html").read_text())
    assert r["title"] == "Ham Hock Colcannon with Fried Eggs"
    assert len(r["ingredients"].splitlines()) == 11
    assert len(r["steps"].splitlines()) == 4
    assert (r["servings"], r["prep_minutes"], r["cook_minutes"]) == (4, 15, 25)


@pytest.mark.parametrize("data", [
    recipe(),
    {"@graph": [{"@type": "WebPage"}, recipe()]},
    [{"@type": "Organization"}, recipe()],
    recipe(**{"@type": ["Recipe", "NewsArticle"]}),
    {"@type": "WebPage", "mainEntity": recipe()},
])
def test_finds_the_recipe_wherever_it_sits(data):
    assert parse_recipe(page(data))["title"] == "Toast"


def test_sections_and_nested_steps():
    r = parse_recipe(page(recipe(recipeInstructions=[
        {"@type": "HowToSection", "name": "For the mash", "itemListElement": [
            {"@type": "HowToStep", "text": "Boil the potatoes."},
            {"@type": "HowToStep", "text": "Mash them."}]},
        {"@type": "HowToStep", "text": "Serve."},
    ])))
    assert r["steps"] == "For the mash:\nBoil the potatoes.\nMash them.\nServe."


def test_missing_optional_fields():
    r = parse_recipe(page(recipe()))
    assert (r["servings"], r["prep_minutes"], r["cook_minutes"]) == (None, None, None)


def test_html_entities_bullets_and_yield_text():
    r = parse_recipe(page(recipe(
        recipeIngredient=["• 2 cups flour", "<span>1 tsp salt &amp; pepper</span>"],
        recipeInstructions="<p>1. Mix.</p><p>2. Bake at 350&deg;F.</p>",
        recipeYield=["Serves 6", "6"])))
    assert r["ingredients"] == "2 cups flour\n1 tsp salt & pepper"
    assert r["steps"] == "Mix.\nBake at 350°F."
    assert r["servings"] == 6


@pytest.mark.parametrize("html", [
    "<html><body>No data here</body></html>",
    page({"@type": "Article", "name": "Not a recipe"}),
    page({"@type": "Recipe", "name": "Empty"}),
    '<script type="application/ld+json">{ not json</script>',
])
def test_no_usable_recipe(html):
    assert parse_recipe(html) is None


@pytest.mark.parametrize("text,expected", [
    ("PT15M", 15), ("PT1H30M", 90), ("P0DT2H", 120), (None, None), ("", None),
    ("PT0M", None), ("15 minutes", None),
])
def test_duration(text, expected):
    assert minutes(text) == expected


@pytest.mark.parametrize("line", ["2 and 1/4 cups flour", "2 & 1/4 cups flour"])
def test_and_fraction_becomes_a_mixed_number(line):
    text = parse_recipe(page(recipe(recipeIngredient=[line])))["ingredients"]
    assert text == "2 1/4 cups flour"
    row = parse_ingredients(text)[0]
    assert (row["quantity"], row["unit"], row["name"]) == (2.25, "cup", "flour")
