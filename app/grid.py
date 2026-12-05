"""Span logic for the recipe grid view. Pure functions: no database, easy to test."""
import re

# Sentences that belong above the grid: oven preheat and pan preparation.
# Cooking times and temperatures ("Bake 30 to 40 minutes") are NOT here; they stay in their step.
_PREP_SENTENCE = re.compile(
    r"^(preheat|pre-heat|heat (the |your )?oven|grease|butter and flour|butter (a|an|the) |line (a|an|the) |"
    r"lightly (grease|oil|spray|flour|butter)|spray (a|an|the) |set (a|the) (oven )?rack|position (a|the) (oven )?rack)",
    re.I,
)
_SENTENCES = re.compile(r"(?<=[.!?])\s+(?=[A-Z])")


def lift_prep(steps: list[dict]) -> list[dict]:
    """Move preheat and pan-prep sentences out of cooking steps.

    Returns steps in the same shape: each such sentence becomes its own prep step (same
    position as the step it came from) and the cooking step keeps its other sentences. A
    step that is nothing but prep sentences becomes prep lines entirely. The stored step
    text is never changed; this only affects what the grid shows.
    """
    out, seen = [], set()
    for s in steps:
        text = s.get("text")
        if s["is_prep"] and text:  # one line per sentence, like the printed-card layout
            for sentence in _SENTENCES.split(text.strip()):
                if sentence not in seen:
                    seen.add(sentence)
                    out.append({**s, "text": sentence})
            continue
        if not text:
            out.append(s)
            continue
        keep = []
        for sentence in _SENTENCES.split(text.strip()):
            if _PREP_SENTENCE.match(sentence):
                if sentence not in seen:
                    seen.add(sentence)
                    out.append({**s, "text": sentence, "is_prep": True})
            else:
                keep.append(sentence)
        if keep:
            out.append({**s, "text": " ".join(keep)})
    return out


def build_grid(ingredients: list[dict], steps: list[dict]) -> dict:
    """Work out which ingredient rows each step cell covers.

    ingredients: dicts with "position" and "step_no" (None = not assigned).
    steps: dicts with "position" and "is_prep", in any order.

    Returns {"prep": [...], "columns": [...], "ingredients": [...]}:
      prep         full-width lines above the grid: prep steps, plus any step that
                   comes before every ingredient (it has nothing to span)
      columns      one per grid step: {"step", "start", "rows", "new"}; start is always 1
      ingredients  the ingredients in grid row order (by step, then position)
    """
    steps = sorted(lift_prep(steps), key=lambda s: s["position"])
    cooking = [s for s in steps if not s["is_prep"]]
    first = cooking[0]["position"] if cooking else None
    last = cooking[-1]["position"] if cooking else None

    def joins_at(ing):
        n = ing.get("step_no")
        if n is None:
            return first
        # a step number past the last cooking step still joins at the last one,
        # so no ingredient is ever dropped from the grid
        return min(n, last) if last is not None else n

    ordered = sorted(
        ingredients,
        key=lambda i: (joins_at(i) if joins_at(i) is not None else 0, i["position"]),
    )

    prep = [s for s in steps if s["is_prep"]]
    columns = []
    shown = 0  # rows already covered by the previous column
    for s in cooking:
        rows = sum(1 for i in ordered if joins_at(i) <= s["position"])
        if rows == 0:
            prep.append(s)  # before every ingredient: shown as a prep line
        else:
            # "new" = the ingredients this step adds (used by the stacked phone layout)
            columns.append({"step": s, "start": 1, "rows": rows, "new": ordered[shown:rows]})
            shown = rows
    prep.sort(key=lambda s: s["position"])
    return {"prep": prep, "columns": columns, "ingredients": ordered}


def parse_steps(text: str) -> list[dict]:
    """One step per non-blank line; a leading "prep:" marks a prep line."""
    steps = []
    for line in (text or "").splitlines():
        line = line.strip()
        if not line:
            continue
        is_prep = line.lower().startswith("prep:")
        if is_prep:
            line = line[5:].strip()
        if line:
            steps.append({"position": len(steps) + 1, "text": line, "is_prep": is_prep})
    return steps


def steps_to_text(steps: list[dict]) -> str:
    """The reverse of parse_steps, for filling the edit form."""
    return "\n".join(("prep: " if s["is_prep"] else "") + s["text"] for s in steps)
