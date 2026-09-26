"use server";

import { refresh } from "next/cache";
import { redirect } from "next/navigation";
import { allocateShifts } from "@/lib/allocator";
import { requireAdmin } from "@/lib/auth";
import { loadMembers, loadQueue, toPerson } from "@/lib/members";
import { isRole } from "@/lib/roles";
import type { ActionResult, Shift } from "@/lib/types";

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const DATE = /^\d{4}-\d{2}-\d{2}$/;
const TIME = /^\d{2}:\d{2}(:\d{2})?$/;
const count = (v: unknown) => Math.max(0, Math.min(500, Math.floor(Number(v) || 0)));

async function assertUnlocked(planId: string) {
  const { supabase } = await requireAdmin();
  const { data } = await supabase.from("shift_plan").select("locked_at").eq("id", planId).single();
  if (!data) return "Fant ikke planen.";
  if (data.locked_at) return "Planen er låst. Lås opp for å endre.";
  return null;
}

function cleanShifts(shifts: Shift[]): Shift[] | string {
  const cleaned: Shift[] = [];
  for (const s of shifts) {
    const name = String(s.name ?? "").trim();
    if (!name && !s.shift_date) continue;
    if (!name) return "Alle skift må ha et navn.";
    if (!DATE.test(s.shift_date ?? "")) return `Skiftet «${name}» mangler dato.`;
    const start = s.start_time && TIME.test(s.start_time) ? s.start_time : null;
    const end = s.end_time && TIME.test(s.end_time) ? s.end_time : null;
    if (start && end && end <= start) return `Skiftet «${name}» slutter før det starter.`;
    cleaned.push({
      id: UUID.test(s.id) ? s.id : crypto.randomUUID(),
      shift_date: s.shift_date,
      start_time: start,
      end_time: end,
      name,
      n_genf: count(s.n_genf),
      n_hjelpementor: count(s.n_hjelpementor),
      n_mentor: count(s.n_mentor),
    });
  }
  return cleaned;
}

async function saveShiftsInternal(planId: string, shifts: Shift[]): Promise<ActionResult & { shifts?: Shift[] }> {
  const { supabase } = await requireAdmin();
  const cleaned = cleanShifts(shifts);
  if (typeof cleaned === "string") return { error: cleaned };
  const { error } = await supabase.rpc("save_shifts", { p_plan_id: planId, p_shifts: cleaned });
  if (error) return { error: error.message };
  return { shifts: cleaned };
}

export async function saveShifts(planId: string, shifts: Shift[]): Promise<ActionResult> {
  const result = await saveShiftsInternal(planId, shifts);
  if (result.error) return result;
  refresh();
  return { message: "Skiftene er lagret." };
}

export async function allocate(planId: string, shifts: Shift[]): Promise<ActionResult> {
  const saved = await saveShiftsInternal(planId, shifts);
  if (saved.error || !saved.shifts) return saved;
  if (!saved.shifts.length) return { error: "Legg inn minst ett skift først." };

  const { supabase } = await requireAdmin();
  const [members, { data: unavailable }] = await Promise.all([
    loadMembers(supabase),
    supabase.from("plan_unavailable").select("user_id").eq("plan_id", planId),
  ]);
  const away = new Set((unavailable ?? []).map((u) => u.user_id));
  const queue = (await loadQueue(supabase, members)).filter((m) => !away.has(m.id));

  const result = allocateShifts(
    queue.map(toPerson),
    saved.shifts.map((s) => ({
      id: s.id,
      date: s.shift_date,
      needs: { genf: s.n_genf, hjelpementor: s.n_hjelpementor, mentor: s.n_mentor },
    })),
    new Map(queue.map((m) => [m.id, { count: m.count, lastDate: m.lastShiftDate }])),
  );
  const assignments = [...result.assigned].flatMap(([shiftId, ps]) =>
    ps.map((p) => ({ shift_id: shiftId, user_id: p.id, role: p.role })),
  );
  const { error } = await supabase.rpc("save_shift_assignments", { p_plan_id: planId, p_assignments: assignments });
  if (error) return { error: error.message };

  refresh();
  const missing = [...result.shortages.values()].reduce(
    (sum, s) => sum + Object.values(s).reduce((n, v) => n + (v ?? 0), 0),
    0,
  );
  return { message: `Fordelte ${assignments.length} plasser.` + (missing ? ` ${missing} plass(er) står tomme.` : "") };
}

export async function setUnavailable(planId: string, userIds: string[]): Promise<ActionResult> {
  const { supabase } = await requireAdmin();
  const locked = await assertUnlocked(planId);
  if (locked) return { error: locked };
  const { error } = await supabase.rpc("set_plan_unavailable", {
    p_plan_id: planId,
    p_user_ids: userIds.filter((u) => UUID.test(u)),
  });
  if (error) return { error: error.message };
  refresh();
  return {};
}

export async function addToShift(planId: string, shiftId: string, userId: string): Promise<ActionResult> {
  const { supabase, admin } = await requireAdmin();
  const locked = await assertUnlocked(planId);
  if (locked) return { error: locked };
  const member = (await loadMembers(supabase)).find((m) => m.id === userId);
  if (!member || !isRole(member.role)) return { error: "Personen kan ikke settes på skift." };
  const { error } = await supabase
    .from("shift_assignment")
    .insert({ shift_id: shiftId, user_id: userId, role: member.role, assigned_by: admin.id });
  if (error) return { error: error.code === "23505" ? "Personen står allerede på skiftet." : error.message };
  refresh();
  return {};
}

export async function removeFromShift(planId: string, shiftId: string, userId: string): Promise<ActionResult> {
  const { supabase } = await requireAdmin();
  const locked = await assertUnlocked(planId);
  if (locked) return { error: locked };
  const { error } = await supabase.from("shift_assignment").delete().eq("shift_id", shiftId).eq("user_id", userId);
  if (error) return { error: error.message };
  refresh();
  return {};
}

export async function setLocked(planId: string, locked: boolean): Promise<ActionResult> {
  const { supabase, admin } = await requireAdmin();
  const { error } = await supabase
    .from("shift_plan")
    .update(locked ? { locked_at: new Date().toISOString(), locked_by: admin.id } : { locked_at: null, locked_by: null })
    .eq("id", planId);
  if (error) return { error: error.message };
  refresh();
  return { message: locked ? "Planen er låst, og køen er oppdatert." : "Planen er låst opp." };
}

export async function deletePlan(planId: string) {
  const { supabase } = await requireAdmin();
  const { error } = await supabase.from("shift_plan").delete().eq("id", planId);
  if (error) throw new Error(error.message);
  redirect("/skift");
}
