"use server";

import { refresh } from "next/cache";
import { requireAdmin } from "@/lib/auth";
import { loadMembers, loadQueue } from "@/lib/members";
import type { ActionResult } from "@/lib/types";

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export async function saveAdjustments(changes: { userId: string; adjustment: number }[]): Promise<ActionResult> {
  const { supabase, admin } = await requireAdmin();
  const rows = changes
    .filter((c) => UUID.test(c.userId) && Number.isFinite(c.adjustment))
    .map((c) => ({ user_id: c.userId, queue_adjustment: Math.round(c.adjustment), updated_by: admin.id }));
  if (!rows.length) return {};
  const { error } = await supabase.from("member_settings").upsert(rows);
  if (error) return { error: error.message };
  refresh();
  return { message: `Lagret ${rows.length} justering(er).` };
}

/** Setter alle i køen til køtall 0. Historikken i låste planer beholdes. */
export async function resetQueue(): Promise<ActionResult> {
  const { supabase, admin } = await requireAdmin();
  const queue = await loadQueue(supabase, await loadMembers(supabase));
  const { error } = await supabase
    .from("member_settings")
    .upsert(queue.map((m) => ({ user_id: m.id, queue_adjustment: -m.lockedShifts, updated_by: admin.id })));
  if (error) return { error: error.message };
  refresh();
  return { message: "Køen er nullstilt." };
}
