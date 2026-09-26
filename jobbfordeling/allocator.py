"""Fordelingslogikk for lørdagsjobber og skiftplaner.

Ren Python uten Streamlit/database, slik at den er enkel å teste.
"""
from __future__ import annotations

import random
from dataclasses import dataclass, field

ROLES = ("genf", "hjelpementor", "mentor")
ROLE_LABELS = {"genf": "Gen-F", "hjelpementor": "Hjelpementor", "mentor": "Mentor", "u13": "U13", "unknown": "Ukjent"}

GENDER_PREFS = ("likegyldig", "blandet", "gutter", "jenter")
_REQUIRED_GENDER = {"gutter": "M", "jenter": "K"}
# Strenge kjønnskrav fylles først, så de ikke blir "spist opp" av jobber uten krav
_PREF_ORDER = {"gutter": 0, "jenter": 0, "blandet": 1, "likegyldig": 2}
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
    gender: str | None = None  # "M", "K" eller None (ukjent)


@dataclass
class Slot:
    """En under-jobb (lørdag) eller et skift."""
    id: str
    name: str
    needs: dict[str, int]
    gender_pref: str = "likegyldig"
    date: str | None = None  # ISO-dato, brukes for skift


@dataclass
class Allocation:
    assigned: dict[str, list[Person]]
    unassigned: list[Person]
    shortages: dict[str, dict[str, int]]  # slot id -> rolle -> antall som mangler
    substitutes: set[tuple[str, str]] = field(default_factory=set)  # (slot id, person id) utenfor rolle


def _fits(person: Person, pref: str) -> bool:
    required = _REQUIRED_GENDER.get(pref)
    return required is None or person.gender == required


def _choose(candidates: list[Person], pref: str, current: list[Person]) -> Person | None:
    """Første kandidat (i prioritert rekkefølge) som oppfyller kjønnskravet til jobben."""
    if pref == "blandet":
        boys = sum(p.gender == "M" for p in current)
        girls = sum(p.gender == "K" for p in current)
        if boys != girls:
            wanted = "M" if boys < girls else "K"
            for p in candidates:
                if p.gender == wanted:
                    return p
    for p in candidates:
        if _fits(p, pref):
            return p
    return None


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

    ordered = sorted(slots, key=lambda s: _PREF_ORDER.get(s.gender_pref, 2))
    assigned: dict[str, list[Person]] = {s.id: [] for s in slots}
    missing = {s.id: {r: max(0, int(s.needs.get(r, 0))) for r in ROLES} for s in slots}
    substitutes: set[tuple[str, str]] = set()

    def take(slot: Slot, candidates: list[Person]) -> Person | None:
        person = _choose(candidates, slot.gender_pref, assigned[slot.id])
        if person:
            pool.remove(person)
            assigned[slot.id].append(person)
        return person

    def fill_rounds(candidates_for) -> None:
        progress = True
        while progress:
            progress = False
            for slot in ordered:
                for role in ROLES:
                    if missing[slot.id][role] > 0:
                        person = take(slot, candidates_for(role))
                        if person:
                            missing[slot.id][role] -= 1
                            progress = True
                            if person.role != role:
                                substitutes.add((slot.id, person.id))

    fill_rounds(lambda role: [p for p in pool if p.role == role])

    if allow_substitutes:
        def substitute_candidates(role: str) -> list[Person]:
            return [p for sub in _SUBSTITUTES[role] for p in pool if p.role == sub]
        fill_rounds(substitute_candidates)

    if fill_remaining and slots:
        planned = {s.id: max(1, sum(s.needs.get(r, 0) for r in ROLES)) for s in slots}
        while pool:
            open_slots = sorted(
                (s for s in ordered if any(_fits(p, s.gender_pref) for p in pool)),
                key=lambda s: len(assigned[s.id]) / planned[s.id],
            )
            if not open_slots:
                break
            take(open_slots[0], pool)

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

    for shift in sorted(shifts, key=lambda s: (s.date or "", _PREF_ORDER.get(s.gender_pref, 2))):
        busy = {p.id for s in shifts if s.date == shift.date for p in assigned[s.id]}
        for role in ROLES:
            for _ in range(max(0, int(shift.needs.get(role, 0)))):
                candidates = sorted(
                    (p for p in people if p.role == role and p.id not in busy),
                    key=lambda p: tuple(state[p.id]),
                )
                person = _choose(candidates, shift.gender_pref, assigned[shift.id])
                if person is None:
                    missing[shift.id][role] += 1
                    continue
                assigned[shift.id].append(person)
                busy.add(person.id)
                state[person.id][0] += 1
                state[person.id][1] = shift.date or ""

    used = {p.id for ps in assigned.values() for p in ps}
    unassigned = [p for p in people if p.id not in used]
    return Allocation(assigned, unassigned, _shortages(shifts, missing))
