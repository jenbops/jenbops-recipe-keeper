"""Clean pasted recipe text and propose grid steps. Pure functions: no database."""
import re

from .grid import _PREP_SENTENCE, _SENTENCES, _VERBS

_INVISIBLE = re.compile("[​-‍⁠﻿︎️⃣]")
# emoji and pictograph blocks; fractions, degree signs and accented letters are all outside them
_EMOJI = re.compile("[\U0001f000-\U0001faff☀-➿⬀-⯿⌀-⏿]")
_TRANSLATE = str.maketrans({
    " ": " ", " ": " ", "\t": " ",
    "‘": "'", "’": "'", "“": '"', "”": '"',
    "‐": "-", "‑": "-",
})
# a marker counts only when whitespace follows it, so "-18°C" and "1-2 tbsp" are safe
_MARKER = re.compile(r"^(?:[•●▪◦*\-–—·►✓☐]\s+|[•●▪◦►✓☐]|#{1,6}\s+)+")
_NUMBERING = re.compile(r"^(?:step\s*\d+\s*[:.)\-]?|\d{1,2}[.)])(?:\s+|$)", re.I)
_HASHTAGS = re.compile(r"(?:(?:^|\s)#[^\W\d]\w*)+\s*$")
_JUNK = re.compile(
    r"^(gather (the |all )?(your )?ingredients\.?|jump to (the )?recipe|print( recipe)?|save( recipe)?|"
    r"pin( recipe| it)?|share|advertisement|(photo|image)( credit)?( by|:).*|.*\bfood studios?\b.*|"
    r"(recipe )?by [A-Z][\w.'-]*( [A-Z][\w.'-]*){0,3}|[\d.]+\s*(stars?)?\s*\(?[\d,]*\s*(ratings?|reviews?|votes?)\)?|"
    r"[\d,]+\s*(ratings?|reviews?|votes?|photos?)|nutrition( facts| information)?\b.*|"
    r"(calories|protein|carbs|carbohydrates|fat|fib(er|re))\s*:.*)$",
    re.I,
)
_TIP = re.compile(r"^(quick shortcut|shortcut|tips?|notes?|storage|variations?)\b", re.I)
_LABEL_NO_COLON = re.compile(r"^(for the [^\d,.:]{2,40}|optional toppings)$", re.I)
_MORE_VERBS = set("""preheat prep prepare make finish assemble split sear spray grease nestle scatter top blanch
enjoy dip stuff add slice air microwave let""".split())
# "Grease the dish then layer ...": the action after the prep must stay a cooking step
_THEN_ACTION = re.compile(r",?\s+(?:and\s+)?then\s+|,?\s+and\s+(?=(?:slice|chop|dice|peel|layer|mix|whisk|season)\b)")


def clean_line(line: str) -> str:
    """Remove web noise from one line. Safe to run again."""
    while True:
        before = line
        line = _EMOJI.sub("", _INVISIBLE.sub("", line)).translate(_TRANSLATE)
        line = line.replace("**", "").replace("__", "")
        line = re.sub(r" {2,}", " ", line).strip()
        line = _MARKER.sub("", line).strip()
        if line == before:
            return line


def _lines(text: str, tags: list, dropped: list):
    """Yield (raw, cleaned, was_heading) for each line worth keeping."""
    for raw in (text or "").splitlines():
        if not raw.strip():
            continue
        heading = bool(re.match(r"^\s*(#{1,6}\s|\*\*.*\*\*\s*$|\*\*\d)", raw))
        line = clean_line(raw)
        found = _HASHTAGS.search(line)
        if found:
            for tag in re.findall(r"#(\w+)", found.group(0)):
                if tag.lower() not in tags:
                    tags.append(tag.lower())
            line = line[:found.start()].strip()
            if not line:
                dropped.append(raw.strip())
        if not line:
            continue
        if _JUNK.match(line):
            dropped.append(line)
            continue
        yield raw, line, heading


def clean_ingredients(text: str) -> tuple[str, list[str], list[str]]:
    """Return (cleaned text, hashtag tag candidates, dropped lines)."""
    tags, dropped, out = [], [], []
    for _, line, heading in _lines(text, tags, dropped):
        if not line.endswith(":") and ":" not in line and (heading or _LABEL_NO_COLON.match(line)):
            line += ":"  # so the ingredient parser sees a section label, not an ingredient
        out.append(line)
    return "\n".join(out), tags, dropped


def clean_steps_text(text: str) -> str:
    """The free-text steps with the noise removed. Headings and tips are kept."""
    lines = (_NUMBERING.sub("", line).strip() for _, line, _ in _lines(text, [], []))
    return "\n".join(line for line in lines if line)


def _has_verb(line: str) -> bool:
    words = re.findall(r"[a-zé]+", line.lower())
    return any(w in _VERBS or w in _MORE_VERBS for w in words)


def _is_heading(line: str, marked: bool) -> bool:
    return len(line.split()) <= 7 and not line.endswith((".", "!", "?")) and (marked or line[:1].isupper())


def clean_steps(text: str) -> dict:
    """Return {"steps", "tags", "dropped", "incomplete"}.

    A short line with no end punctuation is a heading and is joined to the line under it.
    Preheat and pan-prep sentences become their own prep steps.
    """
    tags, dropped, steps, seen_prep = [], [], [], set()
    heading, in_tip, last = None, False, ""
    for _, line, marked in _lines(text, tags, dropped):
        line = _NUMBERING.sub("", line).strip()
        if not line:
            continue
        if _TIP.match(line) and _is_heading(line, marked):
            dropped.append(line)
            in_tip = True
            continue
        if in_tip:
            dropped.append(line)
            continue
        last = line
        if _is_heading(line, marked):
            if heading:
                dropped.append(heading)
            heading = line.rstrip(":")
            continue
        if not _has_verb(line):
            dropped.append(line)
            continue
        head, sep, body = line.partition(": ")
        if not (sep and len(head.split()) <= 5 and not re.search(r"\d", head)):
            head, body = heading, line
        heading = None
        keep = []
        sentences = []
        for sentence in _SENTENCES.split(body):
            parts = _THEN_ACTION.split(sentence, maxsplit=1) if _PREP_SENTENCE.match(sentence) else [sentence]
            if len(parts) == 2:
                parts = [parts[0].rstrip(",.") + ".", parts[1][:1].upper() + parts[1][1:]]
            sentences += parts
        for sentence in sentences:
            if _PREP_SENTENCE.match(sentence):
                if sentence not in seen_prep:
                    seen_prep.add(sentence)
                    steps.append({"text": sentence, "is_prep": True})
            else:
                keep.append(sentence)
        if keep:
            body = " ".join(keep)
            steps.append({"text": f"{head}: {body}" if head else body, "is_prep": False})
    if heading:
        dropped.append(heading)
    for position, step in enumerate(steps, 1):
        step["position"] = position
    steps = [{"position": s["position"], "text": s["text"], "is_prep": s["is_prep"]} for s in steps]
    incomplete = bool(last) and not last.rstrip('")').endswith((".", "!", "?"))
    return {"steps": steps, "tags": tags, "dropped": dropped, "incomplete": incomplete}


_STOP = set("""a an and or of the to for with in on at as plus about approx approximately optional taste fresh
freshly large medium small extra light lightly whole total cup cups tbsp tablespoon tablespoons tsp teaspoon
teaspoons lb lbs oz ounce ounces g kg ml gram grams pinch clove cloves can cans head slices sliced chopped diced
minced grated shredded finely thinly cooked dried ground black white green red yellow lean low your choice
other into pieces cut peeled used i you""".split())


def _words(text: str) -> set[str]:
    out = set()
    for w in re.findall(r"[a-zé]+", text.lower()):
        if w == "greens":  # leafy greens, not the color
            out.add(w)
            continue
        if w in _STOP:
            continue
        if w.endswith("ies"):
            w = w[:-3] + "y"
        elif w.endswith("oes"):
            w = w[:-2]
        elif w.endswith("s") and not w.endswith("ss"):
            w = w[:-1]
        w = {"parm": "parmesan", "veggie": "vegetable"}.get(w, w)
        if w not in _STOP:
            out.add(w)
    return out


_SPICES = _words("salt pepper paprika garlic onion powder cayenne chilli oregano seasoning spice")


def _key_words(line: str) -> set[str]:
    """The words that name the ingredient, without amounts and preparation notes."""
    text = re.sub(r"\([^)]*\)", " ", line).strip()
    name, dash, rest = text.partition(" — ")
    if dash:  # "Tomato paste — 2 tbsp"; a "Seasonings" line lists its names after the dash
        return _words(rest if "seasonings" in name.lower() else name)
    if text.lower().startswith("to taste "):
        return _words(" ".join(text.split()[2:4]))
    return _words(re.split(r"[,;]", text)[0])


def _matching_steps(keys: set[str], cooking: list[dict]) -> list[tuple[int, set]]:
    """Steps that share the most words with the ingredient, in order."""
    found = []
    for s in cooking:
        text = s["text"]
        if "powder" not in keys:  # "onion powder" in a step is not the fresh onion
            text = re.sub(r"\b(garlic|onion) powder\b", " ", text, flags=re.I)
        found.append((s["position"], keys & _words(text)))
    most = max((len(shared) for _, shared in found), default=0)
    return [(p, shared) for p, shared in found if most and len(shared) == most]


def match_ingredients(rows: list[dict], steps: list[dict]) -> list[dict]:
    """For each parsed ingredient row: {"step_no", "reason"}. step_no None = first step."""
    cooking = [s for s in steps if not s["is_prep"]]
    first_n, first_step = 0, None
    for s in cooking:
        m = re.search(r"first (\d+|two|three|four|five|six|seven|eight|nine|ten) ingredients", s["text"], re.I)
        if m:
            word = m.group(1).lower()
            numbers = "two three four five six seven eight nine ten".split()
            first_n, first_step = int(word) if word.isdigit() else numbers.index(word) + 2, s["position"]
            break

    def mentioning(*words):
        return [s["position"] for s in cooking if _words(s["text"]) & set(words)]

    out, used = [], {}
    for index, row in enumerate(rows):
        if index < first_n:
            out.append({"step_no": first_step, "reason": f"first {first_n} ingredients"})
            continue
        line = row["original_text"]
        keys = _key_words(line)
        found = _matching_steps(keys, cooking) or _matching_steps(
            _words(re.sub(r"\([^)]*\)", " ", line).split(" — ")[0]), cooking)
        if found:
            # the same ingredient listed again in another section joins its next mention
            name = frozenset(keys)
            section_before, step_before = used.get(name, (None, 0))
            after = step_before if name in used and section_before != row.get("section") else 0
            step, shared = next((f for f in found if f[0] > after), found[0])
            used[name] = (row.get("section"), step)
            out.append({"step_no": step, "reason": ", ".join(sorted(shared))})
            continue
        section = (row.get("section") or "").lower()
        kind = next((k for k in ("sauce", "dip", "filling", "topping") if k in section), None)
        step, reason = None, None
        if kind and mentioning(kind):
            step, reason = mentioning(kind)[-1], f"section: {kind}"
        elif _words(line) & _SPICES and mentioning("seasoning"):
            step, reason = mentioning("seasoning")[0], "a seasoning"
        elif "garnish" in line.lower() and cooking:
            step, reason = cooking[-1]["position"], "garnish"
        out.append({"step_no": step, "reason": reason})
    return out
