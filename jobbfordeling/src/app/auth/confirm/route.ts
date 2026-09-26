import type { EmailOtpType } from "@supabase/supabase-js";
import { redirect } from "next/navigation";
import type { NextRequest } from "next/server";
import { createClient } from "@/lib/supabase/server";

/**
 * Mottar innloggingslenken. Støtter både `token_hash` (anbefalt e-postmal, virker på tvers
 * av enheter) og `code` (standardmalen, må åpnes i samme nettleser som ba om lenken).
 */
export async function GET(request: NextRequest) {
  const { searchParams } = request.nextUrl;
  const supabase = await createClient();

  const tokenHash = searchParams.get("token_hash");
  const type = searchParams.get("type") as EmailOtpType | null;
  const code = searchParams.get("code");

  const { error } = tokenHash && type
    ? await supabase.auth.verifyOtp({ token_hash: tokenHash, type })
    : code
      ? await supabase.auth.exchangeCodeForSession(code)
      : { error: new Error("Mangler token") };

  // Relativ redirect, så innloggingscookien følger med uansett vertsnavn
  redirect(error ? "/login?error=lenke" : "/");
}
