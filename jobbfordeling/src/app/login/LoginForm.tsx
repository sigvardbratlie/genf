"use client";

import { useActionState, useState } from "react";
import { Alert, Button, Input } from "@/components/ui";
import { authenticate, type LoginState } from "./actions";

export function LoginForm() {
  const [mode, setMode] = useState<"login" | "signup">("login");
  const [state, action, pending] = useActionState<LoginState, FormData>(authenticate, {});
  const signup = mode === "signup";

  return (
    <form action={action} className="flex flex-col gap-3">
      <input type="hidden" name="mode" value={mode} />
      <Input name="email" type="email" placeholder="E-post" autoComplete="email" required autoFocus className="py-2" />
      <Input
        name="password"
        type="password"
        placeholder={signup ? "Velg passord (minst 8 tegn)" : "Passord"}
        autoComplete={signup ? "new-password" : "current-password"}
        minLength={8}
        required
        className="py-2"
      />
      <Button variant="primary" disabled={pending} className="py-2">
        {pending ? "Et øyeblikk …" : signup ? "Lag bruker" : "Logg inn"}
      </Button>
      {state.error && <Alert tone="red">{state.error}</Alert>}
      {state.message && <Alert tone="neutral">{state.message}</Alert>}
      <button
        type="button"
        onClick={() => setMode(signup ? "login" : "signup")}
        className="text-sm text-foreground/60 hover:text-foreground hover:underline"
      >
        {signup ? "Har du bruker? Logg inn" : "Første gang? Lag passord"}
      </button>
    </form>
  );
}
