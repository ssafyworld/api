import json
from dataclasses import dataclass
from pathlib import Path

CATEGORIES = ("hat", "glasses", "top")
MS_PER_MINUTE = 60_000


@dataclass(frozen=True)
class Item:
    id: str
    category: str
    name: str
    price_ms: int


def load_items(entries):
    items = {}
    for entry in entries:
        item_id = entry["id"]
        if item_id in items:
            raise ValueError(f"duplicate item id: {item_id}")
        if entry["category"] not in CATEGORIES:
            raise ValueError(f"unknown category: {item_id}")
        if entry["price_minutes"] <= 0:
            raise ValueError(f"price must be positive: {item_id}")
        items[item_id] = Item(item_id, entry["category"], entry["name"], entry["price_minutes"] * MS_PER_MINUTE)
    return items


ITEMS = load_items(json.loads(Path(__file__).with_name("costumes.json").read_text(encoding="utf-8")))


def get_item(item_id):
    return ITEMS.get(item_id)


def all_items():
    return list(ITEMS.values())
