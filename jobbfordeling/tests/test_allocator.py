import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from allocator import Person, Slot, allocate_saturday, allocate_shifts  # noqa: E402


def people(role: str, n: int, gender: str | None = None, prefix: str = "") -> list[Person]:
    genders = [gender] * n if gender else ["M" if i % 2 else "K" for i in range(n)]
    return [Person(f"{prefix}{role}{i}", f"{role} {i}", role, genders[i]) for i in range(n)]


def slot(id: str, genf=0, hm=0, mentor=0, pref="likegyldig", date=None) -> Slot:
    return Slot(id, id, {"genf": genf, "hjelpementor": hm, "mentor": mentor}, pref, date)


# ---------- lørdag ----------

def test_saturday_fills_role_needs_exactly():
    pool = people("genf", 20) + people("hjelpementor", 5) + people("mentor", 5)
    slots = [slot(f"job{i}", genf=4, hm=1, mentor=1) for i in range(5)]
    result = allocate_saturday(pool, slots, seed=1)
    for s in slots:
        roles = Counter(p.role for p in result.assigned[s.id])
        assert roles == {"genf": 4, "hjelpementor": 1, "mentor": 1}
    assert not result.unassigned and not result.shortages


def test_saturday_nobody_twice():
    pool = people("genf", 30)
    result = allocate_saturday(pool, [slot("a", genf=10), slot("b", genf=10)], seed=2, fill_remaining=True)
    ids = [p.id for ps in result.assigned.values() for p in ps]
    assert len(ids) == len(set(ids)) == 30


def test_saturday_shortage_is_spread_evenly():
    pool = people("genf", 7)
    result = allocate_saturday(pool, [slot("a", genf=5), slot("b", genf=5)], seed=3)
    sizes = sorted(len(ps) for ps in result.assigned.values())
    assert sizes == [3, 4]
    assert sum(s["genf"] for s in result.shortages.values()) == 3


def test_saturday_strict_gender_respected_and_reserved_first():
    pool = people("genf", 4, "M", "m") + people("genf", 4, "K", "k")
    # "a" har ikke krav og står først, men "b" skal likevel få alle guttene
    result = allocate_saturday(pool, [slot("a", genf=4), slot("b", genf=4, pref="gutter")], seed=4)
    assert all(p.gender == "M" for p in result.assigned["b"])
    assert len(result.assigned["b"]) == 4


def test_saturday_mixed_gender_is_balanced():
    pool = people("genf", 10, "M", "m") + people("genf", 10, "K", "k")
    result = allocate_saturday(pool, [slot("a", genf=6, pref="blandet"), slot("b", genf=6, pref="blandet")], seed=5)
    for ps in result.assigned.values():
        assert Counter(p.gender for p in ps) == {"M": 3, "K": 3}


def test_saturday_substitutes_fill_empty_role():
    pool = people("genf", 4) + people("mentor", 3)
    result = allocate_saturday(pool, [slot("a", genf=4, hm=2, mentor=1)], seed=6, allow_substitutes=True)
    assert len(result.assigned["a"]) == 7
    assert len(result.substitutes) == 2
    assert not result.shortages


def test_saturday_fill_remaining_proportional():
    pool = people("genf", 30)
    result = allocate_saturday(pool, [slot("big", genf=10), slot("small", genf=5)], seed=7, fill_remaining=True)
    assert not result.unassigned
    assert len(result.assigned["big"]) == 20 and len(result.assigned["small"]) == 10


def test_saturday_without_fill_remaining_leaves_rest():
    pool = people("genf", 12)
    result = allocate_saturday(pool, [slot("a", genf=10)], seed=8)
    assert len(result.unassigned) == 2


# ---------- skift ----------

def test_shifts_everyone_before_anyone_twice():
    pool = people("genf", 10)
    shifts = [slot(f"s{i}", genf=3, date=f"2026-10-0{i + 1}") for i in range(7)]  # 21 plasser, 10 personer
    result = allocate_shifts(pool, shifts, {}, seed=9)
    counts = Counter(p.id for ps in result.assigned.values() for p in ps)
    assert len(counts) == 10
    assert max(counts.values()) - min(counts.values()) <= 1


def test_shifts_queue_order_is_respected():
    pool = people("genf", 6)
    queue = {p.id: (1, "2026-09-01") for p in pool}
    queue["genf4"] = (0, "")
    queue["genf5"] = (0, "")
    result = allocate_shifts(pool, [slot("s", genf=2, date="2026-10-01")], queue, seed=10)
    assert {p.id for p in result.assigned["s"]} == {"genf4", "genf5"}


def test_shifts_longest_wait_goes_first_on_tie():
    pool = people("genf", 3)
    queue = {"genf0": (1, "2026-09-20"), "genf1": (1, "2026-09-01"), "genf2": (1, "2026-09-10")}
    result = allocate_shifts(pool, [slot("s", genf=1, date="2026-10-01")], queue, seed=11)
    assert result.assigned["s"][0].id == "genf1"


def test_shifts_no_double_booking_same_day():
    pool = people("mentor", 2)
    shifts = [slot("a", mentor=2, date="2026-10-01"), slot("b", mentor=1, date="2026-10-01")]
    result = allocate_shifts(pool, shifts, {}, seed=12)
    assert len(result.assigned["a"]) == 2
    assert result.shortages == {"b": {"mentor": 1}}


def test_shifts_draw_is_random_among_ties():
    pool = people("genf", 20)
    shifts = [slot("s", genf=1, date="2026-10-01")]
    picks = {allocate_shifts(pool, shifts, {}, seed=s).assigned["s"][0].id for s in range(30)}
    assert len(picks) > 5
