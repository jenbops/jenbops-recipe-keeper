from app.grid import build_grid, parse_steps, steps_to_text

# Brownies: ingredient positions 1-9, step positions 1-7 (two prep lines come first)
BROWNIE_STEPS = [
    {"position": 1, "is_prep": True},   # butter and flour an 8x8 pan
    {"position": 2, "is_prep": True},   # preheat oven
    {"position": 3, "is_prep": False},  # melt
    {"position": 4, "is_prep": False},  # mix
    {"position": 5, "is_prep": False},  # mix (eggs)
    {"position": 6, "is_prep": False},  # fold in
    {"position": 7, "is_prep": False},  # bake
]
BROWNIE_INGREDIENTS = [
    {"position": 1, "step_no": 3},   # butter
    {"position": 2, "step_no": 4},   # sugar
    {"position": 3, "step_no": 4},   # vanilla
    {"position": 4, "step_no": 4},   # espresso
    {"position": 5, "step_no": 5},   # eggs
    {"position": 6, "step_no": 6},   # flour
    {"position": 7, "step_no": 6},   # cocoa
    {"position": 8, "step_no": 6},   # baking soda
    {"position": 9, "step_no": 6},   # salt
]


def spans(grid):
    return [c["rows"] for c in grid["columns"]]


def test_brownie_spans():
    grid = build_grid(BROWNIE_INGREDIENTS, BROWNIE_STEPS)
    assert spans(grid) == [1, 4, 5, 9, 9]
    assert [c["start"] for c in grid["columns"]] == [1] * 5
    assert [s["position"] for s in grid["prep"]] == [1, 2]


def test_no_steps():
    grid = build_grid(BROWNIE_INGREDIENTS, [])
    assert grid["columns"] == [] and grid["prep"] == []
    assert [i["position"] for i in grid["ingredients"]] == list(range(1, 10))


def test_single_step_takes_every_ingredient():
    ings = [{"position": n, "step_no": 1} for n in range(1, 10)]
    grid = build_grid(ings, [{"position": 1, "is_prep": False}])
    assert spans(grid) == [9]


def test_step_before_every_ingredient_becomes_a_prep_line():
    steps = [{"position": 1, "is_prep": False}, {"position": 2, "is_prep": False}]
    ings = [{"position": n, "step_no": 2} for n in range(1, 4)]
    grid = build_grid(ings, steps)
    assert [c["step"]["position"] for c in grid["columns"]] == [2]
    assert [s["position"] for s in grid["prep"]] == [1]


def test_all_unassigned_join_first_non_prep_step():
    ings = [{"position": n, "step_no": None} for n in range(1, 4)]
    grid = build_grid(ings, BROWNIE_STEPS)
    assert spans(grid) == [3, 3, 3, 3, 3]


def test_moving_an_ingredient_to_a_later_step_changes_spans():
    ings = [dict(i) for i in BROWNIE_INGREDIENTS]
    ings[0]["step_no"] = 5  # butter now joins at the second mix
    grid = build_grid(ings, BROWNIE_STEPS)
    # melt now precedes every ingredient, so it becomes a prep line, not a column
    assert [c["step"]["position"] for c in grid["columns"]] == [4, 5, 6, 7]
    assert spans(grid) == [3, 5, 9, 9]
    assert [s["position"] for s in grid["prep"]] == [1, 2, 3]


def test_step_with_no_ingredients_spans_like_the_step_before():
    grid = build_grid(BROWNIE_INGREDIENTS, BROWNIE_STEPS)
    assert grid["columns"][-1]["rows"] == grid["columns"][-2]["rows"] == 9


def test_ingredients_are_ordered_by_step_then_position():
    ings = [
        {"position": 1, "step_no": 6},
        {"position": 2, "step_no": 3},
        {"position": 3, "step_no": 3},
    ]
    grid = build_grid(ings, BROWNIE_STEPS)
    assert [i["position"] for i in grid["ingredients"]] == [2, 3, 1]


def test_prep_steps_are_never_columns():
    grid = build_grid(BROWNIE_INGREDIENTS, BROWNIE_STEPS)
    assert all(not c["step"]["is_prep"] for c in grid["columns"])


def test_new_ingredients_per_step():
    grid = build_grid(BROWNIE_INGREDIENTS, BROWNIE_STEPS)
    assert [len(c["new"]) for c in grid["columns"]] == [1, 3, 1, 4, 0]


def test_step_number_past_the_last_step_is_not_dropped():
    ings = [{"position": 1, "step_no": 3}, {"position": 2, "step_no": 99}]
    grid = build_grid(ings, BROWNIE_STEPS)
    assert grid["columns"][-1]["rows"] == 2


def test_parse_steps_and_back():
    text = "prep: Butter the pan\nMelt butter\n\nMix"
    steps = parse_steps(text)
    assert [(s["position"], s["is_prep"]) for s in steps] == [(1, True), (2, False), (3, False)]
    assert steps_to_text(steps) == "prep: Butter the pan\nMelt butter\nMix"


def _t(position, text, is_prep=False):
    return {"position": position, "text": text, "is_prep": is_prep}


CASSEROLE = [
    _t(1, "In a large bowl, combine the first 5 ingredients; transfer to a greased 13x9-in. baking dish."),
    _t(2, "Whisk eggs and milk; pour over top. Refrigerate overnight."),
    _t(3, "Preheat oven to 375°. Remove casserole from refrigerator while oven heats. Bake, uncovered, 30-35 minutes. Let stand 10 minutes."),
]
CASSEROLE_INGS = [{"position": n, "step_no": 1 if n <= 5 else 2} for n in range(1, 8)]


def test_preheat_sentence_is_lifted_out_of_a_longer_step():
    grid = build_grid(CASSEROLE_INGS, CASSEROLE)
    assert [p["text"] for p in grid["prep"]] == ["Preheat oven to 375°."]
    last = grid["columns"][-1]["step"]["text"]
    assert last == "Remove casserole from refrigerator while oven heats. Bake, uncovered, 30-35 minutes. Let stand 10 minutes."
    assert "Preheat" not in last


def test_baking_time_and_temperature_stay_in_the_step():
    steps = [_t(1, "Mix."), _t(2, "Bake at 350°F (170°C) for 30 to 40 minutes.")]
    grid = build_grid([{"position": 1, "step_no": 1}], steps)
    assert grid["prep"] == []
    assert "30 to 40 minutes" in grid["columns"][-1]["step"]["text"]


def test_abbreviation_does_not_split_a_pan_sentence():
    steps = [_t(1, "Grease a 13x9-in. baking dish. Mix everything."), _t(2, "Bake.")]
    grid = build_grid([{"position": 1, "step_no": 1}], steps)
    assert [p["text"] for p in grid["prep"]] == ["Grease a 13x9-in. baking dish."]
    assert grid["columns"][0]["step"]["text"] == "Mix everything."


def test_step_that_is_only_preheat_and_pan_prep_becomes_prep_lines():
    steps = [_t(1, "Preheat oven to 350°F. Butter and flour an 8x8-in pan."), _t(2, "Melt butter."), _t(3, "Bake.")]
    grid = build_grid([{"position": 1, "step_no": 2}], steps)
    assert [p["text"] for p in grid["prep"]] == ["Preheat oven to 350°F.", "Butter and flour an 8x8-in pan."]
    assert [c["step"]["position"] for c in grid["columns"]] == [2, 3]


def test_the_same_preheat_line_is_shown_once():
    steps = [_t(1, "Preheat oven to 350°F.", True), _t(2, "Preheat oven to 350°F. Mix."), _t(3, "Bake.")]
    grid = build_grid([{"position": 1, "step_no": 2}], steps)
    assert [p["text"] for p in grid["prep"]] == ["Preheat oven to 350°F."]


def test_a_prep_step_with_two_sentences_becomes_two_lines():
    steps = [_t(1, "Preheat oven to 350°F. Grease and flour a Bundt pan.", True), _t(2, "Mix."), _t(3, "Bake 45 minutes.")]
    grid = build_grid([{"position": 1, "step_no": 2}], steps)
    assert [p["text"] for p in grid["prep"]] == ["Preheat oven to 350°F.", "Grease and flour a Bundt pan."]


def test_short_labels_are_one_action():
    from app.grid import short_label
    assert short_label("Melt the butter in a saucepan.") == "melt"
    assert short_label("Fold in the flour, cocoa, baking soda and salt.") == "fold in"
    assert short_label("In a large bowl, combine the first 5 ingredients.") == "combine"
    assert short_label("In another bowl, whisk eggs and milk.") == "whisk"
    assert short_label("Combine: Add all ingredients to the crockpot.") == "combine"


def test_bake_label_has_temperature_and_time():
    from app.grid import short_label
    assert short_label("Bake at 350°F (170°C) for 30 to 40 minutes.") == "bake 350°F 30 to 40 min"
    # temperature comes from the preheat line when the step does not repeat it
    assert short_label("Remove from fridge. Bake, uncovered, 30-35 minutes.", "375°") == "bake 375° 30-35 min"
    assert short_label("Simmer for 10 minutes.") == "simmer 10 min"


def test_grid_columns_carry_labels_and_use_the_preheat_temperature():
    grid = build_grid(CASSEROLE_INGS, CASSEROLE)
    assert [c["label"] for c in grid["columns"]] == ["combine", "whisk", "bake 375° 30-35 min"]


def test_bake_label_prefers_the_oven_temperature_and_keeps_heading_times():
    from app.grid import short_label
    assert short_label("Bake until the chicken reaches 165°F, about 10 minutes.", "425°F") == "bake 425°F 10 min"
    assert short_label("Bake: Brush with oil. Bake for 15–18 minutes.", "400°F") == "bake 400°F 15–18 min"
