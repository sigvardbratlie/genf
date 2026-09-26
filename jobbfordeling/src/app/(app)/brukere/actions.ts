"use server";

import { refresh } from "next/cache";
import { requireAdmin } from "@/lib/auth";
import type { ActionResult } from "@/lib/types";

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export async function saveMemberSettings(
  changes: { userId: string; inShiftQueue: boolean; note: string }[],
): Promise<ActionResult> {
  const { supabase, admin } = await requireAdmin();
  const rows = changes
    .filter((c) => UUID.test(c.userId))
    .map((c) => ({
      user_id: c.userId,
      in_shift_queue: !!c.inShiftQueue,
      note: String(c.note ?? "").trim() || null,
      updated_by: admin.id,
    }));
  if (!rows.length) return {};
  const { error } = await supabase.from("member_settings").upsert(rows);
  if (error) return { error: error.message };
  refresh();
  return { message: `Lagret ${rows.length} endring(er).` };
}
