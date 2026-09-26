"use client";

import { useState } from "react";
import { Feedback } from "@/components/Feedback";
import { Badge, Card, Input } from "@/components/ui";
import { useAction } from "@/components/useAction";
import { roleLabel } from "@/lib/roles";
import type { PersonView } from "@/lib/types";
import { setUnavailable } from "./actions";

export function UnavailablePicker({
  planId,
  locked,
  selected,
  options,
}: {
  planId: string;
  locked: boolean;
  selected: string[];
  options: PersonView[];
}) {
  const [query, setQuery] = useState("");
  const { run, pending, result } = useAction();
  const byId = new Map(options.map((o) => [o.id, o]));
  const chosen = new Set(selected);
  const matches = query.trim()
    ? options.filter((o) => !chosen.has(o.id) && o.name.toLowerCase().includes(query.trim().toLowerCase())).slice(0, 8)
    : [];

  const save = (ids: string[]) => run(() => setUnavailable(planId, ids));

  return (
    <Card>
      <div className="flex flex-wrap gap-2">
        {selected.length === 0 && <span className="text-sm text-foreground/60">Alle i køen er tilgjengelige.</span>}
        {selected.map((id) => (
          <Badge key={id} className="gap-1 py-1 text-sm">
            {byId.get(id)?.name ?? "Ukjent"}
            {!locked && (
              <button aria-label="Fjern" disabled={pending} onClick={() => save(selected.filter((s) => s !== id))} className="ml-1 hover:text-red-600">
                ✕
              </button>
            )}
          </Badge>
        ))}
      </div>
      {!locked && (
        <div className="relative mt-3 max-w-sm">
          <Input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Søk etter navn for å legge til …" className="w-full" />
          {matches.length > 0 && (
            <ul className="absolute z-10 mt-1 w-full rounded-md border border-line bg-surface shadow-lg">
              {matches.map((m) => (
                <li key={m.id}>
                  <button
                    className="flex w-full justify-between px-3 py-1.5 text-left text-sm hover:bg-muted"
                    onClick={() => {
                      save([...selected, m.id]);
                      setQuery("");
                    }}
                  >
                    {m.name} <span className="text-foreground/50">{roleLabel(m.role)}</span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
      <div className="mt-2">
        <Feedback result={result} pending={pending} />
      </div>
    </Card>
  );
}
