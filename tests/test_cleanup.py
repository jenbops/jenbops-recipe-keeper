import pytest

from app import repo
from app.cleanup import clean_ingredients, clean_line, clean_steps, clean_steps_text, match_ingredients
from app.convert import apply_recipe
from app.ingredients import parse_ingredients
from tests.conftest import make_recipe

# a shortened sample of a pasted recipe: markdown, emojis, a heading per step, a cut-off end
PASTED_INGREDIENTS = """**For the Zucchini Boats:**\r
\r
- 4 medium zucchini\r
- 1 tbsp olive oil\r
"""
PASTED_STEPS = """**1. Prepare the Zucchini Boats 🥒**\r
\r
Preheat oven to 400°F (200°C). Slice zucchini in half lengthwise.\r
\r
**2. Pre-Bake the Zucchini 🔥**\r
\r
Brush zucchini halves with olive oil and bake for 10 minutes.\r
\r
**3. Stuff the Zucchini"""


@pytest.mark.parametrize("marker", list("•●▪◦*-–—·►✓☐"))
def test_leading_markers_are_removed(marker):
    assert clean_line(f"{marker} 2 eggs") == "2 eggs"


def test_amounts_fractions_and_degrees_survive():
    for text in ["1-2 tbsp oil", "-18°C freezer", "½ cup milk", "¼ tsp salt", "⅓ cup", "Bake at 400°F (200°C)"]:
        assert clean_line(text) == text


def test_invisible_characters_quotes_and_spaces():
    assert clean_line("﻿1 cup of​  “whole‑milk”⁠ ") == '1 cup of "whole-milk"'


def test_emojis_and_variation_selectors_are_removed():
    assert clean_line("🌶️ Spices of your choice") == "Spices of your choice"
    assert clean_line("- 1 small onion, diced 🧅") == "1 small onion, diced"


def test_section_labels_are_still_detected():
    text, _, _ = clean_ingredients("### 🥬 CABBAGE & FILLING\n- 1 cabbage\nFor the filling\n- 2 eggs\ncrust:\n1 cup flour")
    assert [r["section"] for r in parse_ingredients(text)] == ["CABBAGE & FILLING", "For the filling", "Crust"]


def test_hashtags_become_tag_candidates():
    text, tags, dropped = clean_ingredients("2 eggs #Breakfast #easy\n#Dinner #Quick")
    assert text == "2 eggs"
    assert tags == ["breakfast", "easy", "dinner", "quick"]


@pytest.mark.parametrize("junk", [
    "Gather the ingredients.", "Jump to recipe", "Print", "Save", "4.8 (213 ratings)",
    "213 reviews", "By Jane Doe", "Calories: 330", "Photo by A. Cook", "Nutrition Facts (per serving)",
    "Dotdash Meredith Food Studios",
])
def test_non_recipe_lines_are_dropped(junk):
    result = clean_steps(f"{junk}\nMix the flour.")
    assert [s["text"] for s in result["steps"]] == ["Mix the flour."]
    assert junk in result["dropped"]


def test_step_numbering_is_removed():
    result = clean_steps("1. Mix.\n2) Bake.\nStep 3: Serve.\n4.\nCool.")
    assert [s["text"] for s in result["steps"]] == ["Mix.", "Bake.", "Serve.", "Cool."]


def test_preheat_becomes_a_prep_step_and_headings_are_kept():
    result = clean_steps("Prep Cabbage: Preheat oven to 375°F. Cut the core out.")
    assert result["steps"] == [
        {"position": 1, "text": "Preheat oven to 375°F.", "is_prep": True},
        {"position": 2, "text": "Prep Cabbage: Cut the core out.", "is_prep": False},
    ]


def test_pasted_sample_before_and_after():
    ingredients, _, _ = clean_ingredients(PASTED_INGREDIENTS)
    assert ingredients == "For the Zucchini Boats:\n4 medium zucchini\n1 tbsp olive oil"
    result = clean_steps(PASTED_STEPS)
    assert [s["text"] for s in result["steps"]] == [
        "Preheat oven to 400°F (200°C).",
        "Prepare the Zucchini Boats: Slice zucchini in half lengthwise.",
        "Pre-Bake the Zucchini: Brush zucchini halves with olive oil and bake for 10 minutes.",
    ]
    assert result["incomplete"]  # the paste stopped at a heading


def test_a_sentence_cut_off_is_flagged():
    assert clean_steps("Place filling near the bottom of")["incomplete"]
    assert not clean_steps("Serve hot.")["incomplete"]


def test_tip_section_is_not_a_step():
    result = clean_steps("Bake the potatoes.\nQuick shortcut\nMicrowave the potatoes first.")
    assert len(result["steps"]) == 1
    assert "Microwave the potatoes first." in result["dropped"]


def test_cleaning_twice_changes_nothing():
    once, _, _ = clean_ingredients(PASTED_INGREDIENTS)
    assert clean_ingredients(once)[0] == once
    steps = "\n".join(s["text"] for s in clean_steps(PASTED_STEPS)["steps"])
    assert "\n".join(s["text"] for s in clean_steps(steps)["steps"]) == steps


def test_ingredients_join_the_step_that_names_them():
    rows = parse_ingredients("2 eggs\n1 cup flour\nsprinkles\nThe Sauce:\n1 cup yogurt")
    steps = [
        {"position": 1, "text": "Preheat oven.", "is_prep": True},
        {"position": 2, "text": "Whisk the egg.", "is_prep": False},
        {"position": 3, "text": "Fold in flour.", "is_prep": False},
        {"position": 4, "text": "Spread the sauce.", "is_prep": False},
    ]
    found = match_ingredients(rows, steps)
    assert [m["step_no"] for m in found] == [2, 3, None, 4]


def test_first_n_ingredients_phrase():
    rows = parse_ingredients("1 cup a\n1 cup b\n1 cup c")
    steps = [{"position": 1, "text": "Whisk the first 2 ingredients.", "is_prep": False},
             {"position": 2, "text": "Bake.", "is_prep": False}]
    assert [m["step_no"] for m in match_ingredients(rows, steps)] == [1, 1, None]


def test_action_after_pan_prep_stays_a_cooking_step():
    steps = clean_steps("Lightly grease a dish then layer the potatoes.")["steps"]
    assert [(s["text"], s["is_prep"]) for s in steps] == [
        ("Lightly grease a dish.", True), ("Layer the potatoes.", False)]


def test_repeated_ingredient_joins_its_next_mention_and_powder_is_not_fresh():
    rows = parse_ingredients("1 tsp garlic powder\n1 clove garlic\nSauce:\n1 clove garlic")
    steps = [{"position": 1, "text": "Blend the garlic powder.", "is_prep": False},
             {"position": 2, "text": "Fry the garlic.", "is_prep": False},
             {"position": 3, "text": "Simmer tomatoes with garlic.", "is_prep": False}]
    assert [m["step_no"] for m in match_ingredients(rows, steps)] == [1, 2, 3]


def test_two_similar_lines_in_one_section_are_not_a_repeat():
    rows = parse_ingredients("Egg whites\n1 egg")
    steps = [{"position": 1, "text": "Whisk the egg and egg whites.", "is_prep": False},
             {"position": 2, "text": "Cook the eggs.", "is_prep": False}]
    assert [m["step_no"] for m in match_ingredients(rows, steps)] == [1, 1]


def test_stored_steps_text_keeps_headings_and_tips():
    text = clean_steps_text("**1. Cook 🍳**\r\n\r\nFry the egg.\r\nQuick shortcut\r\nUse a microwave.")
    assert text == "Cook\nFry the egg.\nQuick shortcut\nUse a microwave."
    assert clean_steps_text(text) == text


def _pasted(client):
    return make_recipe(client, title="Omelet 🍳", ingredients=PASTED_INGREDIENTS,
                       steps=PASTED_STEPS + " now.", tags=["dinner"])


def test_apply_keeps_the_original_text_by_default(client):
    rid = _pasted(client)
    before = repo.get_recipe(rid)
    assert apply_recipe(rid)
    after = repo.get_recipe(rid)
    assert (after["ingredients"], after["steps"]) == (before["ingredients"], before["steps"])
    assert [r["original_text"] for r in after["ingredient_rows"]] == ["4 medium zucchini", "1 tbsp olive oil"]
    assert after["step_rows"]


def test_apply_twice_changes_nothing_the_second_time(client):
    rid = _pasted(client)
    assert apply_recipe(rid, replace_text=True)
    first = repo.get_recipe(rid)
    assert not apply_recipe(rid, replace_text=True)
    assert repo.get_recipe(rid) == first
    assert first["ingredients"].startswith("For the Zucchini Boats:")
    assert "**" not in first["steps"]
    assert first["title"] == "Omelet 🍳"
    assert client.get(f"/r/{rid}").status_code == 200


def test_emoji_recipe_saves_reloads_and_is_searchable(client):
    rid = make_recipe(client, title="Spicy omelet 🍳", steps="Whisk 🌶️ eggs.")
    assert repo.get_recipe(rid)["title"] == "Spicy omelet 🍳"
    assert [r["id"] for r in repo.list_recipes("omelet")] == [rid]
