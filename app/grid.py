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


_VERBS = set("""add arrange bake baste beat blend boil bring broil brown brush chill chop combine cook cool cover cream cut
deglaze divide dissolve dollop drain drizzle dust fill flip fold form garnish glaze grate grill heat knead layer let line
marinate mash measure melt mix pat peel pierce place pour press pulse puree reduce refrigerate remove reserve rest return
rinse roast roll rub saute sauté scoop scrape season serve set shake shape shred sift simmer slice soak spoon spread
sprinkle squeeze steam stir strain stuff tear taste toast toss transfer trim turn use warm wash whip whisk wrap""".split())
_PARTICLES = {"in", "up", "out", "together", "over", "through", "aside", "off", "down"}
_HEAT = {"bake", "roast", "broil", "grill"}  # these get the oven temperature and time in their label
_TIMED = _HEAT | {"simmer", "boil", "cook", "chill", "refrigerate", "rest", "soak", "cool"}
_TEMP = re.compile(r"(\d{3})\s?(?:°\s?([FC])?|degrees\s?([FC])?|([FC])\b)", re.I)
_TIME = re.compile(r"(\d+(?:\s?(?:to|-|–)\s?\d+)?)\s*(minutes?|mins?|hours?|hrs?)\b", re.I)


def _temp(text: str) -> str | None:
    m = _TEMP.search(text or "")
    if not m:
        return None
    unit = (m.group(2) or m.group(3) or m.group(4) or "").upper()
    return f"{m.group(1)}°{unit}"


def short_label(text: str, oven_temp: str | None = None) -> str:
    """One condensed action for a step, like "melt", "fold in" or "bake 350°F 30 to 40 min".

    Only for the grid column header; the full step text is shown in full below the grid.
    """
    text = (text or "").strip()
    head, sep, rest = text.partition(":")
    if sep and 0 < len(head.split()) <= 3 and not re.search(r"\d", head) and head.split()[0].lower() not in _HEAT:
        return head.strip().lower()  # an author-written heading such as "Combine:" or "Roll & Serve:"
    words = re.findall(r"[A-Za-z’'-]+", text)
    lowered = [w.lower() for w in words]
    heat = next((w for w in lowered if w in _HEAT), None)
    if heat:
        verb, idx = heat, lowered.index(heat)
    else:
        idx = next((i for i, w in enumerate(lowered) if w in _VERBS), 0)
        verb = lowered[idx] if lowered else ""
    if not verb:
        return text[:12].lower()
    label = verb
    if idx + 1 < len(lowered) and lowered[idx + 1] in _PARTICLES:
        label += " " + lowered[idx + 1]
    if verb in _HEAT:
        temp = oven_temp or _temp(text)  # the preheat line wins; a step may mention a meat temperature
        if temp:
            label += " " + temp
    if verb in _TIMED:
        m = _TIME.search(text)
        if m:
            unit = "min" if m.group(2).lower().startswith("m") else "hr"
            label += f" {m.group(1)} {unit}"
    return label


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
      columns      one per grid step: {"step", "label", "start", "rows", "new"}; start is always 1;
                   label is the one-action header ("melt", "bake 350°F 30 to 40 min")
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
    oven = next((t for t in (_temp(p.get("text")) for p in prep) if t), None)
    for c in columns:
        c["label"] = short_label(c["step"].get("text"), oven)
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
