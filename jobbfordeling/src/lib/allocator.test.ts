import { describe, expect, it } from "vitest";
import { allocateSaturday, allocateShifts, type Person, type QueueEntry, type Slot } from "./allocator";
import { currentRole } from "./roles";

const people = (role: string, n: number): Person[] =>
  Array.from({ length: n }, (_, i) => ({ id: `${role}${i}`, name: `${role} ${i}`, role }));

const slot = (id: string, genf = 0, hjelpementor = 0, mentor = 0, date?: string): Slot => ({
  id,
  needs: { genf, hjelpementor, mentor },
  date,
});

const sizes = (a: ReturnType<typeof allocateSaturday>) => [...a.assigned.values()].map((ps) => ps.length);
const countBy = (ps: Person[], key: (p: Person) => string) =>
  ps.reduce<Record<string, number>>((acc, p) => ({ ...acc, [key(p)]: (acc[key(p)] ?? 0) + 1 }), {});

describe("allocateSaturday", () => {
  it("fyller rollekravene eksakt", () => {
    const pool = [...people("genf", 20), ...people("hjelpementor", 5), ...people("mentor", 5)];
    const slots = Array.from({ length: 5 }, (_, i) => slot(`job${i}`, 4, 1, 1));
    const result = allocateSaturday(pool, slots, { seed: 1 });
    for (const s of slots) {
      expect(countBy(result.assigned.get(s.id)!, (p) => p.role)).toEqual({ genf: 4, hjelpementor: 1, mentor: 1 });
    }
    expect(result.unassigned).toEqual([]);
    expect(result.shortages.size).toBe(0);
  });

  it("plasserer ingen to ganger", () => {
    const result = allocateSaturday(people("genf", 30), [slot("a", 10), slot("b", 10)], { seed: 2, fillRemaining: true });
    const ids = [...result.assigned.values()].flat().map((p) => p.id);
    expect(new Set(ids).size).toBe(30);
    expect(ids.length).toBe(30);
  });

  it("sprer mangler jevnt", () => {
    const result = allocateSaturday(people("genf", 7), [slot("a", 5), slot("b", 5)], { seed: 3 });
    expect(sizes(result).sort()).toEqual([3, 4]);
    const missing = [...result.shortages.values()].reduce((sum, s) => sum + (s.genf ?? 0), 0);
    expect(missing).toBe(3);
  });

  it("fyller tomme plasser med annen rolle", () => {
    const pool = [...people("genf", 4), ...people("mentor", 3)];
    const result = allocateSaturday(pool, [slot("a", 4, 2, 1)], { seed: 6, allowSubstitutes: true });
    expect(result.assigned.get("a")!.length).toBe(7);
    expect(result.shortages.size).toBe(0);
  });

  it("fordeler overskudd proporsjonalt", () => {
    const result = allocateSaturday(people("genf", 30), [slot("big", 10), slot("small", 5)], {
      seed: 7,
      fillRemaining: true,
    });
    expect(result.unassigned).toEqual([]);
    expect(sizes(result)).toEqual([20, 10]);
  });

  it("lar resten stå igjen uten fillRemaining", () => {
    const result = allocateSaturday(people("genf", 12), [slot("a", 10)], { seed: 8 });
    expect(result.unassigned.length).toBe(2);
  });

  it("gir tilfeldig trekning", () => {
    const picks = new Set(
      Array.from({ length: 30 }, (_, seed) => allocateSaturday(people("genf", 20), [slot("a", 1)], { seed }).assigned.get("a")![0].id),
    );
    expect(picks.size).toBeGreaterThan(5);
  });
});

describe("allocateShifts", () => {
  it("gir alle ett skift før noen får to", () => {
    const shifts = Array.from({ length: 7 }, (_, i) => slot(`s${i}`, 3, 0, 0, `2026-10-0${i + 1}`));
    const result = allocateShifts(people("genf", 10), shifts, new Map(), { seed: 9 });
    const counts = Object.values(countBy([...result.assigned.values()].flat(), (p) => p.id));
    expect(counts.length).toBe(10);
    expect(Math.max(...counts) - Math.min(...counts)).toBeLessThanOrEqual(1);
  });

  it("respekterer køen", () => {
    const pool = people("genf", 6);
    const queue = new Map<string, QueueEntry>(pool.map((p) => [p.id, { count: 1, lastDate: "2026-09-01" }]));
    queue.set("genf4", { count: 0, lastDate: "" });
    queue.set("genf5", { count: 0, lastDate: "" });
    const result = allocateShifts(pool, [slot("s", 2, 0, 0, "2026-10-01")], queue, { seed: 10 });
    expect(result.assigned.get("s")!.map((p) => p.id).sort()).toEqual(["genf4", "genf5"]);
  });

  it("lar den som har ventet lengst gå først ved likt antall", () => {
    const queue = new Map<string, QueueEntry>([
      ["genf0", { count: 1, lastDate: "2026-09-20" }],
      ["genf1", { count: 1, lastDate: "2026-09-01" }],
      ["genf2", { count: 1, lastDate: "2026-09-10" }],
    ]);
    const result = allocateShifts(people("genf", 3), [slot("s", 1, 0, 0, "2026-10-01")], queue, { seed: 11 });
    expect(result.assigned.get("s")![0].id).toBe("genf1");
  });

  it("gir ingen to skift samme dag", () => {
    const shifts = [slot("a", 0, 0, 2, "2026-10-01"), slot("b", 0, 0, 1, "2026-10-01")];
    const result = allocateShifts(people("mentor", 2), shifts, new Map(), { seed: 12 });
    expect(result.assigned.get("a")!.length).toBe(2);
    expect(result.shortages.get("b")).toEqual({ mentor: 1 });
  });
});

describe("currentRole", () => {
  const today = new Date("2026-09-26");
  it.each([
    ["2011-05-01", "genf"],
    ["2009-05-01", "hjelpementor"],
    ["2010-01-01", "hjelpementor"],
    ["2007-12-31", "mentor"],
    ["2014-03-01", "u13"],
    [null, "unknown"],
  ])("%s -> %s", (birth, role) => {
    expect(currentRole(birth, today)).toBe(role);
  });
});
