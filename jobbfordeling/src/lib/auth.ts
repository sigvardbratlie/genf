import "server-only";
import { redirect } from "next/navigation";
import { cache } from "react";
import { createClient } from "@/lib/supabase/server";

export interface Admin {
  id: string;
  email: string;
  name: string;
}

/**
 * Innlogget admin, ellers redirect. Kalles fra layout og fra hver server action,
 * siden actions kan kalles direkte uten å gå via en side.
 */
export const requireAdmin = cache(async () => {
  const supabase = await createClient();
  const { data: claims } = await supabase.auth.getClaims();
  const email = claims?.claims?.email;
  if (!email) redirect("/login");

  // RLS gir bare treff hvis brukeren selv står i admin-tabellen
  const { data: admin } = await supabase
    .from("admin")
    .select("id, email, name")
    .eq("email", email.toLowerCase())
    .maybeSingle<Admin>();
  if (!admin) redirect("/login?error=ingen-tilgang");
  return { supabase, admin };
});
