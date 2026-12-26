"""
Canonical SortSense Waste Category Catalog.

Centralizes the standardized four-stream waste taxonomy (plastic, paper, metal,
general), sorting guide metadata, visual tokens, and sustainability conversion
factors so JSON APIs and server-rendered Python pages stay strictly consistent.
"""

from __future__ import annotations

from copy import deepcopy
from typing import Any, Dict, List, Optional

STANDARD_CATEGORY_SLUGS: tuple[str, ...] = ("plastic", "paper", "metal", "general")

CATEGORY_LABELS: Dict[str, str] = {
    "plastic": "Plastic recycling",
    "paper": "Paper recycling",
    "metal": "Metal recycling",
    "general": "General waste",
}

CATEGORY_CODE_PREFIX: Dict[str, str] = {
    "plastic": "PL",
    "paper": "PA",
    "metal": "ME",
    "general": "GE",
}

CATEGORY_COLORS: Dict[str, str] = {
    "plastic": "#38A6A0",
    "paper": "#D49A3A",
    "metal": "#71849A",
    "general": "#776F68",
}

STATUS_LABELS: Dict[str, str] = {
    "available": "Available",
    "nearly-full": "Nearly full",
    "full": "Full",
    "unknown": "Status unavailable",
}

CATEGORY_MEDIA: Dict[str, Dict[str, str]] = {
    "plastic": {
        "image_url": (
            "https://images.unsplash.com/photo-1571727153934-b9e0059b7ab2"
            "?q=80&w=1074&auto=format&fit=crop&ixlib=rb-4.1.0&ixid=NHwxMjA3fDA%3D"
        ),
        "alt": "Clean transparent plastic bottles and rigid containers",
        "quick_tip": "Rinse out liquids · Keep bottle caps attached",
        "tint_bg": "#F1FAF8",
        "border_tint": "#CDEAE4",
        "led_name": "Blue LED",
    },
    "paper": {
        "image_url": (
            "https://images.unsplash.com/photo-1654372066379-d8a1c70f7363"
            "?q=80&w=1170&auto=format&fit=crop&ixlib=rb-4.1.0&ixid=NHwxMjA3fDA%3D"
        ),
        "alt": "Clean recyclable paper and flattened cardboard boxes",
        "quick_tip": "Keep dry · Flatten boxes before disposal",
        "tint_bg": "#FDF8EE",
        "border_tint": "#F1DEC0",
        "led_name": "Green LED",
    },
    "metal": {
        "image_url": (
            "https://images.unsplash.com/photo-1689555256964-aeabc20d1d3c"
            "?q=80&w=687&auto=format&fit=crop&ixlib=rb-4.1.0&ixid=NHwxMjA3fDA%3D"
        ),
        "alt": "Clean aluminum beverage cans and metal tins",
        "quick_tip": "Empty residue · Crush cans where possible",
        "tint_bg": "#F3F6FA",
        "border_tint": "#D4DFEC",
        "led_name": "Yellow LED",
    },
    "general": {
        "image_url": (
            "https://images.unsplash.com/photo-1619540034640-0d41b5e0f6fc"
            "?q=80&w=1170&auto=format&fit=crop&ixlib=rb-4.1.0&ixid=NHwxMjA3fDA%3D"
        ),
        "alt": "Everyday non-recyclable waste items and disposable coffee cup",
        "quick_tip": "Food-soiled packaging · Bag messy items",
        "tint_bg": "#F5F4F2",
        "border_tint": "#DFDDD9",
        "led_name": "White LED",
    },
}

CATEGORY_CATALOG: List[Dict[str, Any]] = [
    {
        "slug": "plastic",
        "name": "Plastic",
        "display_label": "Plastic recycling",
        "short_description": "Clean bottles and rigid containers",
        "description": "Campus guidance for eligible plastic containers.",
        "accepts": ["Drink bottles", "Shampoo bottles", "Clean food tubs"],
        "avoids": ["Plastic bags", "Food-soiled packaging", "Foam containers"],
        "preparation": "Empty liquids and lightly rinse containers before disposal.",
        "color": CATEGORY_COLORS["plastic"],
        "media": CATEGORY_MEDIA["plastic"],
        "avg_item_mass_kg": 0.025,
        "co2e_saved_per_kg": 1.85,
    },
    {
        "slug": "paper",
        "name": "Paper",
        "display_label": "Paper recycling",
        "short_description": "Clean paper and flattened cardboard",
        "description": "Guidance for dry, recyclable paper products.",
        "accepts": ["Office paper", "Newspapers", "Flattened cardboard"],
        "avoids": ["Used tissues", "Waxed paper", "Food-soiled card"],
        "preparation": "Keep items dry and flatten cardboard where possible.",
        "color": CATEGORY_COLORS["paper"],
        "media": CATEGORY_MEDIA["paper"],
        "avg_item_mass_kg": 0.045,
        "co2e_saved_per_kg": 1.15,
    },
    {
        "slug": "metal",
        "name": "Metal",
        "display_label": "Metal recycling",
        "short_description": "Empty cans and eligible containers",
        "description": "Campus guidance for common metal packaging.",
        "accepts": ["Drink cans", "Food tins", "Clean foil trays"],
        "avoids": ["Batteries", "Electronics", "Pressurized canisters"],
        "preparation": "Empty and lightly rinse cans. Keep hazardous items separate.",
        "color": CATEGORY_COLORS["metal"],
        "media": CATEGORY_MEDIA["metal"],
        "avg_item_mass_kg": 0.018,
        "co2e_saved_per_kg": 8.40,
    },
    {
        "slug": "general",
        "name": "General waste",
        "display_label": "General waste",
        "short_description": "Items that cannot enter recycling",
        "description": "Guidance for non-recyclable everyday waste.",
        "accepts": ["Used tissues", "Food-soiled wrappers", "Broken ceramics"],
        "avoids": ["Batteries", "Liquids", "Electronic waste"],
        "preparation": "Bag loose or messy waste and keep liquids out.",
        "color": CATEGORY_COLORS["general"],
        "media": CATEGORY_MEDIA["general"],
        "avg_item_mass_kg": 0.035,
        "co2e_saved_per_kg": 0.0,
    },
]


def list_categories() -> List[Dict[str, Any]]:
    """Return a deep copy of all canonical waste categories."""
    return deepcopy(CATEGORY_CATALOG)


def get_category_by_slug(slug: Optional[str]) -> Optional[Dict[str, Any]]:
    """Lookup a single waste category by its canonical slug."""
    if not slug:
        return None
    normalized = slug.strip().lower()
    for item in CATEGORY_CATALOG:
        if item["slug"] == normalized:
            return deepcopy(item)
    return None


def search_categories(
    query: Optional[str] = None,
    category: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Filter sorting guide categories by optional slug and free-text query."""
    selected = (category or "").strip().lower()
    if selected == "all":
        selected = ""
    needle = (query or "").strip().lower()

    results: List[Dict[str, Any]] = []
    for item in CATEGORY_CATALOG:
        if selected and item["slug"] != selected:
            continue
        if needle:
            haystack = " ".join(
                [
                    item["name"],
                    item["short_description"],
                    item["description"],
                    " ".join(item["accepts"]),
                    " ".join(item["avoids"]),
                    item["preparation"],
                ]
            ).lower()
            if needle not in haystack:
                continue
        results.append(deepcopy(item))
    return results

