"use client";

import { useState } from "react";
import { downloadText } from "@/components/download";
import { Feedback } from "@/components/Feedback";
import { Badge, Button, Card, Select } from "@/components/ui";
import { useAction } from "@/components/useAction";
import { fmtDate, fmtTimeRange, toCsv } from "@/lib/format";
import { ROLES, roleLabel } from "@/lib/roles";
import type { PersonView, Shift } from "@/lib/types";
import { addToShift, removeFromShift } from "./actions";

type Assignment = PersonView & { shiftId: string };

export function ShiftResult({
  planId,
  planName,
  locked,
  shifts,
  assignments,
  candidates,
}: {
  planId: string;
  planName: string;
  locked: boolean;
  shifts: Shift[];
  assignments: Assignment[];
  candidates: PersonView[];
}) {
  const { run, pending, result } = useAction();
  const [copied, setCopied] = useState(false);

  const peopleOn = (shiftId: string) =>
    assignments
      .filter((a) => a.shiftId === shiftId)
      .sort((a, b) => ROLES.indexOf(a.role as never) - ROLES.indexOf(b.role as never) || a.name.localeCompare(b.name, "nb"));
  // Hvem som allerede er på et skift samme dag (kan ikke legges til to ganger)
  const busyOn = new Map<string, Set<string>>();
  for (const s of shifts) {
    const set = busyOn.get(s.shift_date) ?? new Set<string>();
    peopleOn(s.id).forEach((p) => set.add(p.id));
    busyOn.set(s.shift_date, set);
  }
  const label = (s: Shift) => [fmtDate(s.shift_date), fmtTimeRange(s.start_time, s.end_time), s.name].filter(Boolean).join(" ");

  const chatText = [
    planName,
    "",
    ...shifts.flatMap((s) => [`*${label(s)}*`, ...peopleOn(s.id).map((p) => `- ${p.name}`), ""]),
  ]
    .join("\n")
    .trim();

  const csv = () =>
    toCsv(
      shifts.flatMap((s) =>
        peopleOn(s.id).map((p) => ({
          Dato: s.shift_date,
          Tid: fmtTimeRange(s.start_time, s.end_time),
          Skift: s.name,
          Navn: p.name,
          Rolle: roleLabel(p.role),
          Telefon: p.phone ?? "",
        })),
      ),
    );

  return (
    <>
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
        {shifts.map((s) => {
          const ps = peopleOn(s.id);
          const busy = busyOn.get(s.shift_date)!;
          return (
            <Card key={s.id}>
              <div className="text-sm text-foreground/60">
                {fmtDate(s.shift_date)} {fmtTimeRange(s.start_time, s.end_time)}
              </div>
              <div className="mb-2 font-semibold">{s.name}</div>
              {ROLES.map((role) => {
                const missing = s[`n_${role}`] - ps.filter((p) => p.role === role).length;
                return missing > 0 ? (
                  <Badge key={role} tone="red" className="mb-2 mr-1">
                    Mangler {missing} {roleLabel(role).toLowerCase()}
                  </Badge>
                ) : null;
              })}
              <ul className="flex flex-col gap-1 text-sm">
                {ps.map((p) => (
                  <li key={p.id} className="flex items-center justify-between gap-2">
                    <span className="truncate">
                      {p.name} <span className="text-foreground/50">{roleLabel(p.role)}</span>
                    </span>
                    {!locked && (
                      <button
                        aria-label={`Fjern ${p.name}`}
                        disabled={pending}
                        onClick={() => run(() => removeFromShift(planId, s.id, p.id))}
                        className="text-foreground/40 hover:text-red-600"
                      >
                        ✕
                      </button>
                    )}
                  </li>
                ))}
              </ul>
              {!locked && (
                <Select
                  value=""
                  disabled={pending}
                  aria-label="Legg til person"
                  onChange={(e) => e.target.value && run(() => addToShift(planId, s.id, e.target.value))}
                  className="mt-3 w-full text-xs"
                >
                  <option value="">+ Legg til person …</option>
                  {ROLES.map((role) => (
                    <optgroup key={role} label={roleLabel(role)}>
                      {candidates
                        .filter((c) => c.role === role && !busy.has(c.id))
                        .map((c) => (
                          <option key={c.id} value={c.id}>{c.name}</option>
                        ))}
                    </optgroup>
                  ))}
                </Select>
              )}
            </Card>
          );
        })}
      </div>

      <div className="mt-4 flex flex-wrap items-center gap-3">
        <Button
          onClick={async () => {
            await navigator.clipboard.writeText(chatText);
            setCopied(true);
            setTimeout(() => setCopied(false), 2000);
          }}
        >
          {copied ? "Kopiert ✓" : "Kopier tekst til chat"}
        </Button>
        <Button onClick={() => downloadText(csv(), `skiftplan-${planName.replace(/\W+/g, "-")}.csv`)}>Last ned (Excel/CSV)</Button>
        <Feedback result={result} pending={pending} />
      </div>
    </>
  );
}
