import json
from dataclasses import dataclass
from pathlib import Path

CATEGORIES = ("hat", "glasses", "top", "weapon")
MS_PER_MINUTE = 60_000


@dataclass(frozen=True)
class Item:
    id: str
    category: str
    name: str
    price_ms: int
    default: bool = False


def load_items(entries):
    items = {}
    for entry in entries:
        item_id = entry["id"]
        if item_id in items:
            raise ValueError(f"duplicate item id: {item_id}")
        if entry["category"] not in CATEGORIES:
            raise ValueError(f"unknown category: {item_id}")
        default = entry.get("default", False)
        price = entry["price_minutes"]
        if (default and price != 0) or (not default and price <= 0):
            raise ValueError(f"invalid price: {item_id}")
        items[item_id] = Item(item_id, entry["category"], entry["name"], price * MS_PER_MINUTE, default)
    return items


def read_entries(name):
    return json.loads(Path(__file__).with_name(name).read_text(encoding="utf-8"))


ITEMS = load_items(read_entries("costumes.json") + read_entries("weapons.json"))


def get_item(item_id):
    return ITEMS.get(item_id)


def all_items():
    return list(ITEMS.values())
