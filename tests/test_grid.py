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
