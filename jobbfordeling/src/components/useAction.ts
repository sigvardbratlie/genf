"use client";

import { useState, useTransition } from "react";
import type { ActionResult } from "@/lib/types";

/** Kjører en server action i en transition og husker siste melding/feil. */
export function useAction() {
  const [pending, startTransition] = useTransition();
  const [result, setResult] = useState<ActionResult>({});

  const run = (action: () => Promise<ActionResult | void>) =>
    startTransition(async () => {
      try {
        setResult((await action()) ?? {});
      } catch (e) {
        setResult({ error: e instanceof Error ? e.message : "Noe gikk galt." });
      }
    });

  return { run, pending, result };
}
