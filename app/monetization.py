from __future__ import annotations

from dataclasses import dataclass

from .config import settings


@dataclass(frozen=True)
class Plan:
    name: str
    unlimited: bool
    priority_queue: bool


FREE = Plan(name="free", unlimited=False, priority_queue=False)
PREMIUM = Plan(name="premium", unlimited=True, priority_queue=True)


def _parse_premium_ids(raw: str) -> set[int]:
    raw = (raw or "").strip()
    if not raw:
        return set()
    out: set[int] = set()
    for part in raw.split(","):
        part = part.strip()
        if not part:
            continue
        try:
            out.add(int(part))
        except ValueError:
            continue
    return out


_PREMIUM_IDS = _parse_premium_ids(settings.premium_user_ids)


def user_plan(user_id: int) -> Plan:
    # Hook: replace with DB/billing provider later
    if user_id in _PREMIUM_IDS:
        return PREMIUM
    return FREE