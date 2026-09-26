/**
 * Fordelingslogikk for lørdagsjobber og skiftplaner.
 * Ren TypeScript uten database/UI, slik at den er enkel å teste.
 */
import { ROLES, type Role } from "./roles";

export interface Person {
  id: string;
  name: string;
  role: string; // genf | hjelpementor | mentor | u13 | unknown
}

/** En under-jobb (lørdag) eller et skift. */
export interface Slot {
  id: string;
  needs: Record<Role, number>;
  date?: string; // ISO-dato, brukes for skift
}

export interface Allocation {
  assigned: Map<string, Person[]>;
  unassigned: Person[];
  /** slot id -> rolle -> antall som mangler */
  shortages: Map<string, Partial<Record<Role, number>>>;
}

/** Hvem som kan fylle en tom plass når rollen er tom (i prioritert rekkefølge). */
const SUBSTITUTES: Record<Role, Role[]> = {
  genf: ["hjelpementor", "mentor"],
  hjelpementor: ["mentor", "genf"],
  mentor: ["hjelpementor"],
};

/** Deterministisk tilfeldighet (mulberry32) når seed er gitt – brukes i tester. */
export function makeRandom(seed?: number): () => number {
  if (seed === undefined) return Math.random;
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function shuffle<T>(items: T[], random: () => number): T[] {
  const result = [...items];
  for (let i = result.length - 1; i > 0; i--) {
    const j = Math.floor(random() * (i + 1));
    [result[i], result[j]] = [result[j], result[i]];
  }
  return result;
}

function need(slot: Slot, role: Role): number {
  return Math.max(0, Math.floor(slot.needs[role] ?? 0));
}

function collectShortages(slots: Slot[], missing: Map<string, Record<Role, number>>) {
  const shortages = new Map<string, Partial<Record<Role, number>>>();
  for (const slot of slots) {
    const short = Object.fromEntries(
      Object.entries(missing.get(slot.id)!).filter(([, n]) => n > 0),
    ) as Partial<Record<Role, number>>;
    if (Object.keys(short).length) shortages.set(slot.id, short);
  }
  return shortages;
}

/**
 * Fordel påmeldte tilfeldig på under-jobber.
 *
 * 1. Rollekravene fylles runde for runde (én per jobb per runde), så eventuelle
 *    mangler spres jevnt i stedet for at siste jobb blir tom.
 * 2. `allowSubstitutes`: tomme plasser fylles med nærmeste annen rolle.
 * 3. `fillRemaining`: de som er igjen fordeles proporsjonalt på jobbene.
 */
export function allocateSaturday(
  people: Person[],
  slots: Slot[],
  options: { seed?: number; allowSubstitutes?: boolean; fillRemaining?: boolean } = {},
): Allocation {
  const pool = shuffle(people, makeRandom(options.seed));
  const assigned = new Map(slots.map((s) => [s.id, [] as Person[]]));
  const missing = new Map(
    slots.map((s) => [s.id, Object.fromEntries(ROLES.map((r) => [r, need(s, r)])) as Record<Role, number>]),
  );

  const fillRounds = (candidatesFor: (role: Role) => Person[]) => {
    let progress = true;
    while (progress) {
      progress = false;
      for (const slot of slots) {
        for (const role of ROLES) {
          const slotMissing = missing.get(slot.id)!;
          if (slotMissing[role] <= 0) continue;
          const person = candidatesFor(role)[0];
          if (!person) continue;
          pool.splice(pool.indexOf(person), 1);
          assigned.get(slot.id)!.push(person);
          slotMissing[role] -= 1;
          progress = true;
        }
      }
    }
  };

  fillRounds((role) => pool.filter((p) => p.role === role));
  if (options.allowSubstitutes) {
    fillRounds((role) => SUBSTITUTES[role].flatMap((sub) => pool.filter((p) => p.role === sub)));
  }

  if (options.fillRemaining && slots.length) {
    const planned = new Map(slots.map((s) => [s.id, Math.max(1, ROLES.reduce((sum, r) => sum + need(s, r), 0))]));
    const load = (s: Slot) => assigned.get(s.id)!.length / planned.get(s.id)!;
    while (pool.length) {
      const slot = slots.reduce((best, s) => (load(s) < load(best) ? s : best));
      assigned.get(slot.id)!.push(pool.shift()!);
    }
  }

  return { assigned, unassigned: pool, shortages: collectShortages(slots, missing) };
}

export interface QueueEntry {
  count: number;
  lastDate: string; // "" hvis aldri hatt skift
}

/**
 * Fordel skift fra køen.
 *
 * Køen sorteres på (antall skift, sist hatt skift, tilfeldig). De som har hatt færrest
 * skift – og lengst siden – trekkes først, så ingen får nytt skift før alle i samme rolle
 * har hatt ett. Like plasser stokkes tilfeldig. Ingen får to skift samme dag.
 */
export function allocateShifts(
  people: Person[],
  shifts: Slot[],
  queue: Map<string, QueueEntry>,
  options: { seed?: number } = {},
): Allocation {
  const random = makeRandom(options.seed);
  const state = new Map(
    people.map((p) => {
      const entry = queue.get(p.id);
      return [p.id, { count: entry?.count ?? 0, lastDate: entry?.lastDate ?? "", tiebreak: random() }];
    }),
  );
  const before = (a: Person, b: Person) => {
    const x = state.get(a.id)!;
    const y = state.get(b.id)!;
    return x.count - y.count || x.lastDate.localeCompare(y.lastDate) || x.tiebreak - y.tiebreak;
  };

  const assigned = new Map(shifts.map((s) => [s.id, [] as Person[]]));
  const missing = new Map(
    shifts.map((s) => [s.id, Object.fromEntries(ROLES.map((r) => [r, 0])) as Record<Role, number>]),
  );

  const chronological = [...shifts].sort((a, b) => (a.date ?? "").localeCompare(b.date ?? ""));
  for (const shift of chronological) {
    const busy = new Set(
      shifts.filter((s) => s.date === shift.date).flatMap((s) => assigned.get(s.id)!.map((p) => p.id)),
    );
    for (const role of ROLES) {
      for (let i = 0; i < need(shift, role); i++) {
        const candidates = people.filter((p) => p.role === role && !busy.has(p.id));
        if (!candidates.length) {
          missing.get(shift.id)![role] += 1;
          continue;
        }
        const person = candidates.reduce((best, p) => (before(p, best) < 0 ? p : best));
        assigned.get(shift.id)!.push(person);
        busy.add(person.id);
        const s = state.get(person.id)!;
        s.count += 1;
        s.lastDate = shift.date ?? "";
      }
    }
  }

  const used = new Set([...assigned.values()].flat().map((p) => p.id));
  return {
    assigned,
    unassigned: people.filter((p) => !used.has(p.id)),
    shortages: collectShortages(shifts, missing),
  };
}
