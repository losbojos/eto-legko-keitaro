"""Пересчёт долей офферов в потоке.

Правила (из видео ТЗ):
- removed → share = 0, в делении не участвует;
- pinned → доля не меняется;
- остаток (100 - сумма pinned) делится между unpinned active;
- лишние проценты от целочисленного деления — офферам с меньшим offer_id.
"""

from __future__ import annotations

from typing import Protocol


class OfferLike(Protocol):
    offer_id: int
    share: int
    pinned: bool
    status: str


def redistribute(offers: list[OfferLike]) -> None:
    active = [o for o in offers if o.status == "active"]
    for offer in offers:
        if offer.status == "removed":
            offer.share = 0

    pinned = [o for o in active if o.pinned]
    unpinned = sorted(
        [o for o in active if not o.pinned],
        key=lambda o: o.offer_id,
    )

    pinned_total = sum(o.share for o in pinned)
    remaining = max(0, 100 - pinned_total)

    if not unpinned:
        return

    base, extra = divmod(remaining, len(unpinned))
    for index, offer in enumerate(unpinned):
        offer.share = base + (1 if index < extra else 0)
