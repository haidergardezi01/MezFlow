"""Kitchen stations used by the menu, orders and the kitchen display (one list everywhere)."""

STATIONS = ("grill", "fry", "hot_kitchen", "beverage")

# Older names that the admin form and starter menu used to save
_LEGACY = {
    "fryer": "fry",
    "drinks": "beverage",
    "bar": "beverage",
    "dessert": "beverage",
    "desserts": "beverage",
    "hot kitchen": "hot_kitchen",
    "hotkitchen": "hot_kitchen",
}


def normalize_station(value: str | None) -> str:
    clean = (value or "").strip().lower()
    clean = _LEGACY.get(clean, clean)
    if clean not in STATIONS:
        raise ValueError(f"Kitchen station must be one of: {', '.join(STATIONS)}.")
    return clean
