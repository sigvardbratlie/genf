"use server";

import { redirect } from "next/navigation";
import { createClient } from "@/lib/supabase/server";

export interface LoginState {
  error?: string;
  message?: string;
}

function readForm(formData: FormData) {
  return {
    email: String(formData.get("email") ?? "").trim().toLowerCase(),
    password: String(formData.get("password") ?? ""),
    mode: formData.get("mode") === "signup" ? "signup" : "login",
  };
}

function describeLoginError(error: { message: string; status?: number; code?: string }): string {
  if (error.code === "invalid_credentials") return "Feil e-post eller passord.";
  if (error.code === "email_not_confirmed") return "E-posten er ikke bekreftet. Slå av «Confirm email» i Supabase (se README).";
  // Nettverksfeil får status 0 – typisk feil NEXT_PUBLIC_SUPABASE_URL
  if (!error.status) return "Får ikke kontakt med Supabase. Sjekk NEXT_PUBLIC_SUPABASE_URL i .env.local og start appen på nytt.";
  console.error("Innlogging feilet:", error);
  return `Innlogging feilet: ${error.message}`;
}

export async function authenticate(_: LoginState, formData: FormData): Promise<LoginState> {
  const { email, password, mode } = readForm(formData);
  if (!/^\S+@\S+\.\S+$/.test(email)) return { error: "Skriv inn en gyldig e-postadresse." };
  if (password.length < 8) return { error: "Passordet må ha minst 8 tegn." };

  const supabase = await createClient();

  if (mode === "signup") {
    const { data, error } = await supabase.auth.signUp({ email, password });
    if (error) {
      if (/already registered|already exists/i.test(error.message)) {
        return { error: "Du har allerede en bruker – logg inn i stedet." };
      }
      // Databasen avviser e-poster som ikke står i admin-tabellen
      if (/database error/i.test(error.message)) {
        return { error: "Denne e-posten har ikke tilgang. Be en av de andre admins legge deg til." };
      }
      return { error: describeLoginError(error) };
    }
    if (!data.session) {
      return { message: "Brukeren er laget, men Supabase krever e-postbekreftelse. Slå av «Confirm email» (se README)." };
    }
    redirect("/");
  }

  const { error } = await supabase.auth.signInWithPassword({ email, password });
  if (error) return { error: describeLoginError(error) };
  redirect("/");
}

export async function signOut() {
  const supabase = await createClient();
  await supabase.auth.signOut();
  redirect("/login");
}
