"use client";

import { useActionState } from "react";
import { Alert, Button, Input } from "@/components/ui";
import { sendMagicLink, type LoginState } from "./actions";

export function LoginForm() {
  const [state, action, pending] = useActionState<LoginState, FormData>(sendMagicLink, {});

  if (state.sentTo) {
    return (
      <Alert tone="neutral">
        Sjekk innboksen til <strong>{state.sentTo}</strong> og trykk på lenken for å logge inn.
      </Alert>
    );
  }
  return (
    <form action={action} className="flex flex-col gap-3">
      <Input name="email" type="email" placeholder="navn@eksempel.no" autoComplete="email" required autoFocus className="py-2" />
      <Button variant="primary" disabled={pending} className="py-2">
        {pending ? "Sender …" : "Send innloggingslenke"}
      </Button>
      {state.error && <Alert tone="red">{state.error}</Alert>}
    </form>
  );
}
