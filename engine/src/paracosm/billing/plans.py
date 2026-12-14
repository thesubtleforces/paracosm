"""The price list: plans, one-off products and the free tier, read from ``tiers.toml``.

Nothing here knows about Telegram or Apple. A product has a price in Stars and a price in
dollars; each platform's own code turns one of them into a purchase.
"""

from __future__ import annotations

import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from paracosm.paths import CONFIG_DIR

TIERS_PATH = CONFIG_DIR / "tiers.toml"
PLAN_PREFIX = "plan:"
PERIOD_SECONDS = 30 * 86_400.0  # the only subscription period Telegram offers
ALLOWANCES = (
    "turns", "builds", "premium_turns", "top_beats", "pictures", "key_art", "voice",
    "cutscenes", "walks", "chronicles",
)  # fmt: skip


class CatalogueError(ValueError):
    pass


@dataclass(frozen=True)
class FreeTier:
    name: str = "Visitor"
    form: str = "short"
    new_stories_per_week: int = 2
    builds_per_week: int = 1
    host_tables_per_week: int = 1
    table_size: int = 4
    daily_cost_cap_usd: float = 0.10
    saves: int = 1  # unfinished stories a player may move between; the rest are kept closed


@dataclass(frozen=True)
class Plan:
    """A monthly plan. ``id`` is how it is named in grants and orders: ``plan:resident``."""

    key: str
    name: str
    rank: int
    stars: int
    usd: float
    enabled: bool = True
    form: str = "full"
    planner: str = "default"
    consistent_characters: bool = False
    chapter_cutscenes: bool = False  # a clip where a chapter closes, not only at the ending
    table_size: int = 4
    backstop_usd_per_day: float = 0.0  # 0 means no backstop
    saves: int = 10  # unfinished stories to move between, and to branch
    forms: tuple[str, ...] = ()  # the lengths to choose between; empty means only ``form``
    allowances: dict[str, int] = field(default_factory=dict)
    apple: str = ""  # its product id in App Store Connect

    @property
    def id(self) -> str:
        return PLAN_PREFIX + self.key

    def allowance(self, what: str) -> int:
        return int(self.allowances.get(what, 0))


@dataclass(frozen=True)
class Product:
    """Something bought once."""

    key: str
    name: str
    stars: int
    usd: float
    enabled: bool = False
    details: dict[str, Any] = field(default_factory=dict)
    apple: str = ""  # its product id in App Store Connect

    @property
    def id(self) -> str:
        return self.key


@dataclass(frozen=True)
class Catalogue:
    free: FreeTier
    plans: dict[str, Plan]
    products: dict[str, Product]
    grace_days: float = 2.0
    founders: int = 100
    usd_per_star: float = 0.013

    @property
    def grace_seconds(self) -> float:
        return self.grace_days * 86_400.0

    def is_plan(self, product_id: str) -> bool:
        return product_id.startswith(PLAN_PREFIX) and self.plan(product_id) is not None

    def on_sale_now(self, product_id: str) -> bool:
        """Whether a product is switched on in the price list."""
        if product_id.startswith(PLAN_PREFIX):
            plan = self.plan(product_id)
            return plan is not None and plan.enabled
        product = self.product(product_id)
        return product is not None and product.enabled

    def plan(self, product_id: str) -> Plan | None:
        """A plan by its id (``plan:resident``) or its bare key."""
        key = product_id[len(PLAN_PREFIX) :] if product_id.startswith(PLAN_PREFIX) else product_id
        return self.plans.get(key)

    def product(self, product_id: str) -> Product | None:
        return self.products.get(product_id)

    def _item(self, product_id: str) -> Plan | Product | None:
        if product_id.startswith(PLAN_PREFIX):
            return self.plan(product_id)
        return self.product(product_id)

    def price(self, product_id: str) -> int | None:
        """What a product costs now, in Stars. None if there is no such product."""
        item = self._item(product_id)
        return None if item is None else item.stars

    def name(self, product_id: str) -> str:
        item = self._item(product_id)
        return product_id if item is None else item.name

    def on_sale(self) -> list[Plan]:
        """The plans a player can buy today, cheapest first."""
        return sorted((p for p in self.plans.values() if p.enabled), key=lambda p: p.rank)

    def usd(self, product_id: str) -> float:
        item = self._item(product_id)
        return 0.0 if item is None else item.usd

    def from_apple(self, store_id: str) -> str | None:
        """What an App Store product id is here: ``plan:resident``, ``chronicle``, or
        None for an id this price list does not know."""
        if not store_id:
            return None
        for plan in self.plans.values():
            if plan.apple == store_id:
                return plan.id
        for product in self.products.values():
            if product.apple == store_id:
                return product.id
        return None


def at_test_prices(catalogue: Catalogue) -> Catalogue:
    """The same price list with everything on sale for 1 Star: for proving, with the
    maker's own Stars, that every kind of purchase and refund really works."""
    return replace(
        catalogue,
        plans={k: replace(p, stars=1, enabled=True) for k, p in catalogue.plans.items()},
        products={k: replace(p, stars=1, enabled=True) for k, p in catalogue.products.items()},
    )


def _whole(raw: dict[str, Any], key: str, where: str, default: int = 0) -> int:
    value = raw.get(key, default)
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise CatalogueError(f"{where}.{key} must be a whole number, zero or more")
    return value


def on_sale(catalogue: Catalogue, sell: Mapping[str, Any]) -> Catalogue:
    """The price list, with the maker's own word on what is offered yet.

    The list that ships says what exists and what it costs, and an update replaces it.
    Whether a plan or a single purchase is on sale is the maker's decision, kept in their
    own settings: ``paracosm set sell.chronicle true``."""
    plans, products = dict(catalogue.plans), dict(catalogue.products)
    for key, offered in sell.items():
        if not isinstance(offered, bool):
            raise CatalogueError(f"sell.{key} must be true or false")
        if key in plans:
            plans[key] = replace(plans[key], enabled=offered)
        elif key in products:
            products[key] = replace(products[key], enabled=offered)
        else:
            raise CatalogueError(f"sell.{key}: the price list has nothing called {key}")
    return replace(catalogue, plans=plans, products=products)


def load_catalogue(path: Path | None = None) -> Catalogue:
    with open(path or TIERS_PATH, "rb") as fh:
        raw = tomllib.load(fh)
    free_raw = dict(raw.get("free", {}))
    free = FreeTier(
        name=str(free_raw.get("name", "Visitor")),
        form=str(free_raw.get("form", "short")),
        new_stories_per_week=_whole(free_raw, "new_stories_per_week", "free", 2),
        builds_per_week=_whole(free_raw, "builds_per_week", "free", 1),
        host_tables_per_week=_whole(free_raw, "host_tables_per_week", "free", 1),
        table_size=_whole(free_raw, "table_size", "free", 4),
        daily_cost_cap_usd=float(free_raw.get("daily_cost_cap_usd", 0.10)),
        saves=max(1, _whole(free_raw, "saves", "free", 1)),
    )
    plans: dict[str, Plan] = {}
    for key, body in (raw.get("plans") or {}).items():
        where = f"plans.{key}"
        stars = _whole(body, "stars", where)
        if not 1 <= stars <= 10_000:
            raise CatalogueError(f"{where}.stars must be between 1 and 10000")
        plans[key] = Plan(
            key=key,
            name=str(body.get("name", key.title())),
            rank=_whole(body, "rank", where, 1),
            stars=stars,
            usd=float(body.get("usd", 0.0)),
            enabled=bool(body.get("enabled", True)),
            form=str(body.get("form", "full")),
            planner=str(body.get("planner", "default")),
            consistent_characters=bool(body.get("consistent_characters", False)),
            chapter_cutscenes=bool(body.get("chapter_cutscenes", False)),
            table_size=_whole(body, "table_size", where, 4),
            backstop_usd_per_day=float(body.get("backstop_usd_per_day", 0.0)),
            saves=max(1, _whole(body, "saves", where, 10)),
            forms=tuple(str(form) for form in body.get("forms") or ()),
            allowances={name: _whole(body, name, where) for name in ALLOWANCES},
            apple=str(body.get("apple", "")),
        )
    ranks = [plan.rank for plan in plans.values()]
    if len(set(ranks)) != len(ranks):
        raise CatalogueError("every plan needs a rank of its own")
    products: dict[str, Product] = {}
    for key, body in (raw.get("products") or {}).items():
        where = f"products.{key}"
        stars = _whole(body, "stars", where)
        if not 1 <= stars <= 10_000:
            raise CatalogueError(f"{where}.stars must be between 1 and 10000")
        known = ("name", "enabled", "stars", "usd", "apple")
        products[key] = Product(
            key=key,
            name=str(body.get("name", key.title())),
            stars=stars,
            usd=float(body.get("usd", 0.0)),
            enabled=bool(body.get("enabled", False)),
            details={k: v for k, v in body.items() if k not in known},
            apple=str(body.get("apple", "")),
        )
    store_ids = [plan.apple for plan in plans.values() if plan.apple]
    store_ids += [product.apple for product in products.values() if product.apple]
    if len(set(store_ids)) != len(store_ids):
        raise CatalogueError("two entries share one App Store product id")
    return Catalogue(
        free=free,
        plans=plans,
        products=products,
        grace_days=float(raw.get("grace_days", 2)),
        founders=_whole(raw, "founders", "tiers", 100),
        usd_per_star=float(raw.get("usd_per_star", 0.013)),
    )
