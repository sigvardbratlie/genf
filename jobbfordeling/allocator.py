"""Fordelingslogikk for lørdagsjobber og skiftplaner.

Ren Python uten Streamlit/database, slik at den er enkel å teste.
"""
from __future__ import annotations

import random
from dataclasses import dataclass, field

ROLES = ("genf", "hjelpementor", "mentor")
ROLE_LABELS = {"genf": "Gen-F", "hjelpementor": "Hjelpementor", "mentor": "Mentor", "u13": "U13", "unknown": "Ukjent"}

# Hvem som kan fylle en tom plass når rollen er tom (i prioritert rekkefølge)
_SUBSTITUTES = {
    "genf": ("hjelpementor", "mentor"),
    "hjelpementor": ("mentor", "genf"),
    "mentor": ("hjelpementor",),
}


@dataclass(frozen=True)
class Person:
    id: str
    name: str
    role: str


@dataclass
class Slot:
    """En under-jobb (lørdag) eller et skift."""
    id: str
    name: str
    needs: dict[str, int]
    date: str | None = None  # ISO-dato, brukes for skift


@dataclass
class Allocation:
    assigned: dict[str, list[Person]]
    unassigned: list[Person]
    shortages: dict[str, dict[str, int]]  # slot id -> rolle -> antall som mangler
    substitutes: set[tuple[str, str]] = field(default_factory=set)  # (slot id, person id) utenfor rolle


def _shortages(slots: list[Slot], missing: dict[str, dict[str, int]]) -> dict[str, dict[str, int]]:
    result = {}
    for slot in slots:
        short = {r: n for r, n in missing[slot.id].items() if n > 0}
        if short:
            result[slot.id] = short
    return result


def allocate_saturday(
    people: list[Person],
    slots: list[Slot],
    *,
    seed: int | None = None,
    allow_substitutes: bool = False,
    fill_remaining: bool = False,
) -> Allocation:
    """Fordel påmeldte tilfeldig på under-jobber.

    1. Rollekravene fylles runde for runde (én per jobb per runde), så eventuelle
       mangler spres jevnt i stedet for at siste jobb blir tom.
    2. `allow_substitutes`: tomme plasser fylles med nærmeste annen rolle.
    3. `fill_remaining`: de som er igjen fordeles proporsjonalt på jobbene.
    """
    rng = random.Random(seed)
    pool = list(people)
    rng.shuffle(pool)

    assigned: dict[str, list[Person]] = {s.id: [] for s in slots}
    missing = {s.id: {r: max(0, int(s.needs.get(r, 0))) for r in ROLES} for s in slots}
    substitutes: set[tuple[str, str]] = set()

    def fill_rounds(candidates_for) -> None:
        progress = True
        while progress:
            progress = False
            for slot in slots:
                for role in ROLES:
                    if missing[slot.id][role] > 0:
                        candidates = candidates_for(role)
                        if not candidates:
                            continue
                        person = candidates[0]
                        pool.remove(person)
                        assigned[slot.id].append(person)
                        missing[slot.id][role] -= 1
                        progress = True
                        if person.role != role:
                            substitutes.add((slot.id, person.id))

    fill_rounds(lambda role: [p for p in pool if p.role == role])

    if allow_substitutes:
        fill_rounds(lambda role: [p for sub in _SUBSTITUTES[role] for p in pool if p.role == sub])

    if fill_remaining and slots:
        planned = {s.id: max(1, sum(s.needs.get(r, 0) for r in ROLES)) for s in slots}
        while pool:
            slot = min(slots, key=lambda s: len(assigned[s.id]) / planned[s.id])
            assigned[slot.id].append(pool.pop(0))

    return Allocation(assigned, pool, _shortages(slots, missing), substitutes)


def allocate_shifts(
    people: list[Person],
    shifts: list[Slot],
    queue: dict[str, tuple[int, str]],
    *,
    seed: int | None = None,
) -> Allocation:
    """Fordel skift fra køen.

    Køen sorteres på (antall skift, sist hatt skift, tilfeldig). De som har hatt færrest
    skift – og lengst siden – trekkes først, så ingen får nytt skift før alle i samme rolle
    har hatt ett. Like plasser stokkes tilfeldig. Ingen får to skift samme dag.
    """
    rng = random.Random(seed)
    state = {}
    for p in people:
        count, last = queue.get(p.id, (0, ""))
        state[p.id] = [count, last or "", rng.random()]

    assigned: dict[str, list[Person]] = {s.id: [] for s in shifts}
    missing = {s.id: {r: 0 for r in ROLES} for s in shifts}

    for shift in sorted(shifts, key=lambda s: s.date or ""):
        busy = {p.id for s in shifts if s.date == shift.date for p in assigned[s.id]}
        for role in ROLES:
            for _ in range(max(0, int(shift.needs.get(role, 0)))):
                candidates = [p for p in people if p.role == role and p.id not in busy]
                if not candidates:
                    missing[shift.id][role] += 1
                    continue
                person = min(candidates, key=lambda p: tuple(state[p.id]))
                assigned[shift.id].append(person)
                busy.add(person.id)
                state[person.id][0] += 1
                state[person.id][1] = shift.date or ""

    used = {p.id for ps in assigned.values() for p in ps}
    unassigned = [p for p in people if p.id not in used]
    return Allocation(assigned, unassigned, _shortages(shifts, missing))
