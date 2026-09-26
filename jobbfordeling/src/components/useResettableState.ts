"use client";

import { useState } from "react";

/**
 * Lokal redigeringstilstand som startes på nytt når data fra serveren endrer seg
 * (f.eks. etter lagring eller når en annen admin har endret noe). Til forskjell fra
 * `key` beholdes resten av komponenten – som tilbakemeldingen fra siste handling.
 */
export function useResettableState<S, T>(source: S, init: (source: S) => T) {
  const serialized = JSON.stringify(source);
  const [seen, setSeen] = useState(serialized);
  const [state, setState] = useState(() => init(source));
  if (seen !== serialized) {
    setSeen(serialized);
    setState(init(source));
  }
  return [state, setState] as const;
}
