"""Span logic for the recipe grid view. Pure functions: no database, easy to test."""


def build_grid(ingredients: list[dict], steps: list[dict]) -> dict:
    """Work out which ingredient rows each step cell covers.

    ingredients: dicts with "position" and "step_no" (None = not assigned).
    steps: dicts with "position" and "is_prep", in any order.

    Returns {"prep": [...], "columns": [...], "ingredients": [...]}:
      prep         full-width lines above the grid: prep steps, plus any step that
                   comes before every ingredient (it has nothing to span)
      columns      one per grid step: {"step", "start", "rows"}; start is always 1
      ingredients  the ingredients in grid row order (by step, then position)
    """
    steps = sorted(steps, key=lambda s: s["position"])
    cooking = [s for s in steps if not s["is_prep"]]
    first = cooking[0]["position"] if cooking else None

    def joins_at(ing):
        return ing["step_no"] if ing.get("step_no") is not None else first

    ordered = sorted(
        ingredients,
        key=lambda i: (joins_at(i) if joins_at(i) is not None else 0, i["position"]),
    )

    prep = [s for s in steps if s["is_prep"]]
    columns = []
    for s in cooking:
        rows = sum(1 for i in ordered if joins_at(i) <= s["position"])
        if rows == 0:
            prep.append(s)  # before every ingredient: shown as a prep line
        else:
            columns.append({"step": s, "start": 1, "rows": rows})
    prep.sort(key=lambda s: s["position"])
    return {"prep": prep, "columns": columns, "ingredients": ordered}
