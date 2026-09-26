import "server-only";
import type { SupabaseClient } from "@supabase/supabase-js";
import { fetchProfiles } from "@/lib/bukcash";
import { currentRole, isRole, type Role } from "@/lib/roles";
import type { Person } from "@/lib/allocator";

export interface Member {
  id: string;
  name: string;
  role: string; // genf | hjelpementor | mentor | u13 | unknown
  age: number | null;
  phone: string | null;
  inShiftQueue: boolean;
  queueAdjustment: number | null;
  note: string;
}

interface MemberSettingsRow {
  user_id: string;
  in_shift_queue: boolean;
  queue_adjustment: number | null;
  note: string | null;
}

/** Aktive medlemmer fra buk.cash (ikke foreldre/deaktiverte) med rolle og lokale innstillinger. */
export async function loadMembers(supabase: SupabaseClient): Promise<Member[]> {
  const [profiles, { data: settings, error }] = await Promise.all([
    fetchProfiles(),
    supabase.from("member_settings").select("user_id, in_shift_queue, queue_adjustment, note"),
  ]);
  if (error) throw error;
  const byUser = new Map((settings as MemberSettingsRow[]).map((s) => [s.user_id, s]));
  const now = Date.now();

  return profiles
    .filter((p) => p.role !== "parent" && !p.deactivated_at)
    .map((p) => {
      const s = byUser.get(p.id);
      const birth = p.date_of_birth ? new Date(p.date_of_birth).getTime() : NaN;
      return {
        id: p.id,
        name: [p.first_name, p.last_name].filter(Boolean).join(" ").trim(),
        role: currentRole(p.date_of_birth),
        age: Number.isNaN(birth) ? null : Math.floor(((now - birth) / (365.25 * 86_400_000)) * 10) / 10,
        phone: p.phone,
        inShiftQueue: s?.in_shift_queue ?? true,
        queueAdjustment: s?.queue_adjustment ?? null,
        note: s?.note ?? "",
      };
    })
    .sort((a, b) => a.name.localeCompare(b.name, "nb"));
}

export const toPerson = (m: Member): Person => ({ id: m.id, name: m.name, role: m.role });

export interface QueueMember extends Member {
  role: Role;
  lockedShifts: number;
  adjustment: number;
  count: number; // køtall = låste skift + justering
  lastShiftDate: string; // "" hvis aldri
}

/**
 * Skiftkøen: aktive i skift-rollene som er med i køen, sortert etter køtall.
 * Nye medlemmer legges inn med samme køtall som den laveste i sin rolle, så de kommer
 * med i inneværende runde uten å få ekstra skift for å "ta igjen" de andre.
 */
export async function loadQueue(supabase: SupabaseClient, members: Member[]): Promise<QueueMember[]> {
  const { data: stats, error } = await supabase
    .from("shift_queue_stats")
    .select("user_id, locked_shifts, last_shift_date");
  if (error) throw error;
  const statsByUser = new Map(
    (stats as { user_id: string; locked_shifts: number; last_shift_date: string }[]).map((s) => [s.user_id, s]),
  );

  const pool = members.filter((m): m is Member & { role: Role } => isRole(m.role) && m.inShiftQueue);
  const shifts = (id: string) => statsByUser.get(id)?.locked_shifts ?? 0;

  const newRows: { user_id: string; queue_adjustment: number }[] = [];
  const adjustments = new Map<string, number>();
  for (const role of new Set(pool.map((m) => m.role))) {
    const inRole = pool.filter((m) => m.role === role);
    const existing = inRole.filter((m) => m.queueAdjustment !== null).map((m) => shifts(m.id) + m.queueAdjustment!);
    const start = existing.length ? Math.min(...existing) : 0;
    for (const m of inRole) {
      if (m.queueAdjustment !== null) {
        adjustments.set(m.id, m.queueAdjustment);
      } else {
        adjustments.set(m.id, start - shifts(m.id));
        newRows.push({ user_id: m.id, queue_adjustment: start - shifts(m.id) });
      }
    }
  }
  if (newRows.length) {
    const { error: initError } = await supabase.rpc("init_queue_adjustments", { p_rows: newRows });
    if (initError) throw initError;
  }

  return pool
    .map((m) => {
      const adjustment = adjustments.get(m.id)!;
      return {
        ...m,
        lockedShifts: shifts(m.id),
        adjustment,
        count: shifts(m.id) + adjustment,
        lastShiftDate: statsByUser.get(m.id)?.last_shift_date ?? "",
      };
    })
    .sort((a, b) => a.count - b.count || a.lastShiftDate.localeCompare(b.lastShiftDate) || a.name.localeCompare(b.name, "nb"));
}
