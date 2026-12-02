"""'Explain this dish' (Module 7).

The explanation is built only from details the restaurant typed in and chose to share
(ingredients, flavour, texture, heat level, portion). Nothing else about the dish is used,
so nothing the restaurant did not say can be stated.

With an AI key configured (Gemini), the shared details are turned into a short friendly
paragraph by the model, which is told to use those details only. Without a key, the same
details are written out directly and the answer says so (source = "restaurant").
"""
import asyncio
import json
import logging
import urllib.error
import urllib.request
from typing import Dict, List, Optional, Tuple

from app.core.config import settings

logger = logging.getLogger("mezflow.explain")

FIELDS = ("ingredients", "flavor", "texture", "heat_level", "portion_size")
LABELS = {
    "en": {"ingredients": "Made with", "flavor": "Flavour", "texture": "Texture", "heat_level": "Spice level", "portion_size": "Portion"},
    "ur": {"ingredients": "اجزاء", "flavor": "ذائقہ", "texture": "بناوٹ", "heat_level": "مرچ", "portion_size": "مقدار"},
}
HEAT_UR = {"none": "بالکل نہیں", "mild": "ہلکی", "medium": "درمیانی", "hot": "تیز", "very hot": "بہت تیز"}

_cache: Dict[Tuple, Tuple[str, str]] = {}


def shared_details(attrs: Optional[dict]) -> Dict[str, object]:
    """The fields the manager filled in AND ticked as shareable. Unknown keys are ignored."""
    attrs = attrs or {}
    shared = attrs.get("shared")
    allowed = set(shared) if isinstance(shared, list) else set(FIELDS)  # older dishes: everything they filled in
    out: Dict[str, object] = {}
    for key in FIELDS:
        if key not in allowed:
            continue
        value = attrs.get(key)
        if key == "ingredients":
            items = [str(v).strip() for v in (value or []) if str(v).strip()] if isinstance(value, list) else []
            if items:
                out[key] = items
        elif isinstance(value, str) and value.strip():
            out[key] = value.strip()
    return out


def _plain(name: str, details: Dict[str, object], lang: str) -> str:
    lab = LABELS[lang]
    parts: List[str] = []
    for key in FIELDS:
        if key not in details:
            continue
        value = details[key]
        if key == "ingredients":
            value = ("، " if lang == "ur" else ", ").join(value)  # type: ignore[arg-type]
        if key == "heat_level" and lang == "ur":
            value = HEAT_UR.get(str(value).lower(), value)
        parts.append(f"{lab[key]}: {value}")
    sep = "۔ " if lang == "ur" else ". "
    return f"{name}{' — ' if parts else ''}{sep.join(parts)}{'۔' if lang == 'ur' else '.'}"


def _prompt(name: str, details: Dict[str, object], lang: str) -> str:
    language = "Urdu (in Urdu script)" if lang == "ur" else "simple English"
    return (
        f"You describe a restaurant dish to a diner in {language}, in 2 or 3 short friendly sentences.\n"
        "Use ONLY the facts in the JSON below. Do not add ingredients, allergens, cooking methods, origins, "
        "health claims or anything else that is not listed. If a fact is missing, do not mention it.\n"
        f"Dish name: {name}\nFacts: {json.dumps(details, ensure_ascii=False)}"
    )


def _gemini(prompt: str) -> str:
    model = settings.AI_MODEL or "gemini-2.0-flash"
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    body = json.dumps({
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.3, "maxOutputTokens": 220},
    }).encode()
    req = urllib.request.Request(url, data=body, method="POST",
                                 headers={"Content-Type": "application/json", "x-goog-api-key": settings.AI_API_KEY})
    with urllib.request.urlopen(req, timeout=12) as r:
        data = json.loads(r.read())
    return data["candidates"][0]["content"]["parts"][0]["text"].strip()


async def explain(item_id, name: str, attrs: Optional[dict], lang: str) -> Optional[dict]:
    """Returns {"text", "source", "fields"} or None when the restaurant shared nothing."""
    lang = "ur" if lang == "ur" else "en"
    details = shared_details(attrs)
    if not details:
        return None
    key = (str(item_id), lang, json.dumps(details, sort_keys=True, ensure_ascii=False), name)
    if key in _cache:
        text, source = _cache[key]
        return {"text": text, "source": source, "fields": list(details)}

    text, source = _plain(name, details, lang), "restaurant"
    if settings.AI_API_KEY and (settings.AI_PROVIDER or "gemini") == "gemini":
        try:
            text = await asyncio.to_thread(_gemini, _prompt(name, details, lang))
            source = "ai"
        except (urllib.error.URLError, KeyError, IndexError, TimeoutError, ValueError) as e:
            logger.warning("AI explanation failed, using the restaurant's details as written: %s", e)
    _cache[key] = (text, source)
    if len(_cache) > 2000:
        _cache.clear()
    return {"text": text, "source": source, "fields": list(details)}
