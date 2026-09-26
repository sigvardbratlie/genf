"use server";

import { redirect } from "next/navigation";
import { requireAdmin } from "@/lib/auth";

export async function createPlan(formData: FormData) {
  const { supabase } = await requireAdmin();
  const name = String(formData.get("name") ?? "").trim();
  if (!name) return;
  const { data, error } = await supabase.from("shift_plan").insert({ name }).select("id").single();
  if (error) throw new Error(error.message);
  redirect(`/skift/${data.id}`);
}
