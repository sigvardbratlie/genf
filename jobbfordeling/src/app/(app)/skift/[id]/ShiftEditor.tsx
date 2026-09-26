"use client";

import { useState } from "react";
import { Feedback } from "@/components/Feedback";
import { NEEDS_HEADERS, NeedsCells } from "@/components/NeedsInputs";
import { Button, Card, Input } from "@/components/ui";
import { useAction } from "@/components/useAction";
import { useResettableState } from "@/components/useResettableState";
import { WEEKDAY_SHORT, addDays, fmtDate, fmtTime, todayIso, weekdayIndex } from "@/lib/format";
import { ROLES, roleLabel } from "@/lib/roles";
import type { Shift } from "@/lib/types";
import { allocate, saveShifts } from "./actions";

const normalize = (shifts: Shift[]) =>
  shifts.map((s) => ({ ...s, start_time: fmtTime(s.start_time) || null, end_time: fmtTime(s.end_time) || null }));

const emptyShift = (date = ""): Shift => ({
  id: crypto.randomUUID(),
  shift_date: date,
  start_time: null,
  end_time: null,
  name: "",
  n_genf: 0,
  n_hjelpementor: 0,
  n_mentor: 0,
});

export function ShiftEditor({
  planId,
  initialShifts,
  locked,
  available,
  hasAllocation,
}: {
  planId: string;
  initialShifts: Shift[];
  locked: boolean;
  available: Record<string, number>;
  hasAllocation: boolean;
}) {
  const initial = normalize(initialShifts);
  const [shifts, setShifts] = useResettableState(initial, (s): Shift[] => s);
  const [showGenerator, setShowGenerator] = useState(!initial.length);
  const { run, pending, result } = useAction();

  const update = (i: number, shift: Shift) => setShifts(shifts.map((s, k) => (k === i ? shift : s)));
  const filled = shifts.filter((s) => s.name.trim() || s.shift_date);
  const dirty = JSON.stringify(filled) !== JSON.stringify(initial);
  const needed = Object.fromEntries(ROLES.map((r) => [r, filled.reduce((sum, s) => sum + s[`n_${r}`], 0)]));

  const onAllocate = () => {
    if (hasAllocation && !confirm("Dette overskriver dagens fordeling i planen, også manuelle endringer. Fortsette?")) return;
    run(() => allocate(planId, filled));
  };

  return (
    <Card>
      {showGenerator && !locked && (
        <Generator
          onAdd={(generated) => {
            setShifts([...filled, ...generated].sort((a, b) => a.shift_date.localeCompare(b.shift_date)));
            setShowGenerator(false);
          }}
          onClose={() => setShowGenerator(false)}
        />
      )}

      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead className="text-left text-foreground/60">
            <tr>
              <th className="px-1 pb-2 font-medium">Dato</th>
              <th className="px-1 pb-2 font-medium">Fra</th>
              <th className="px-1 pb-2 font-medium">Til</th>
              <th className="px-1 pb-2 font-medium">Skift</th>
              {NEEDS_HEADERS.map((h) => (
                <th key={h} className="px-1 pb-2 font-medium">{h}</th>
              ))}
              <th />
            </tr>
          </thead>
          <tbody>
            {shifts.map((s, i) => (
              <tr key={s.id}>
                <td className="px-1 py-1">
                  <Input type="date" value={s.shift_date} disabled={locked} onChange={(e) => update(i, { ...s, shift_date: e.target.value })} />
                  <div className="px-1 text-xs text-foreground/50">{fmtDate(s.shift_date).split(" ")[0]}</div>
                </td>
                <td className="px-1 py-1">
                  <Input type="time" value={s.start_time ?? ""} disabled={locked} onChange={(e) => update(i, { ...s, start_time: e.target.value || null })} />
                </td>
                <td className="px-1 py-1">
                  <Input type="time" value={s.end_time ?? ""} disabled={locked} onChange={(e) => update(i, { ...s, end_time: e.target.value || null })} />
                </td>
                <td className="px-1 py-1">
                  <Input value={s.name} placeholder="F.eks. Kiosk" disabled={locked} onChange={(e) => update(i, { ...s, name: e.target.value })} className="w-full min-w-32" />
                </td>
                <NeedsCells row={s} disabled={locked} onChange={(row) => update(i, row)} />
                <td className="px-1 py-1 text-right">
                  {!locked && (
                    <Button variant="ghost" aria-label="Fjern skift" onClick={() => setShifts(shifts.filter((_, k) => k !== i))}>
                      ✕
                    </Button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <p className="mt-3 text-sm text-foreground/60">
        Plasser / tilgjengelige i køen: {ROLES.map((r) => `${roleLabel(r)} ${needed[r]}/${available[r] ?? 0}`).join(" · ")}.
        Flere plasser enn personer betyr at noen får mer enn ett skift.
      </p>

      {!locked && (
        <div className="mt-4 flex flex-wrap items-center gap-3">
          <Button onClick={() => setShifts([...shifts, emptyShift(shifts.at(-1)?.shift_date ?? "")])}>+ Legg til skift</Button>
          {!showGenerator && <Button onClick={() => setShowGenerator(true)}>Generer for flere uker …</Button>}
          <Button disabled={pending || !dirty} onClick={() => run(() => saveShifts(planId, filled))}>
            Lagre skift
          </Button>
          <Button variant="primary" disabled={pending || !filled.length} onClick={onAllocate}>
            {hasAllocation ? "Fordel på nytt" : "Fordel skift"}
          </Button>
          {dirty && !pending && <span className="text-sm text-foreground/60">Ulagrede endringer</span>}
          <Feedback result={result} pending={pending} />
        </div>
      )}
    </Card>
  );
}

function Generator({ onAdd, onClose }: { onAdd: (shifts: Shift[]) => void; onClose: () => void }) {
  const [start, setStart] = useState(todayIso());
  const [weeks, setWeeks] = useState(4);
  const [days, setDays] = useState<number[]>([weekdayIndex(todayIso())]);
  const [template, setTemplate] = useState<Shift>({ ...emptyShift(), name: "Skift", n_genf: 2, n_hjelpementor: 1, n_mentor: 1 });

  const generate = () => {
    const dates = Array.from({ length: weeks * 7 }, (_, i) => addDays(start, i)).filter((d) => days.includes(weekdayIndex(d)));
    onAdd(dates.map((d) => ({ ...template, id: crypto.randomUUID(), shift_date: d })));
  };

  return (
    <div className="mb-4 rounded-md border border-line bg-muted/50 p-3 text-sm">
      <div className="mb-2 font-medium">Generer skift</div>
      <div className="flex flex-wrap items-end gap-3">
        <label className="flex flex-col gap-1">
          Fra dato
          <Input type="date" value={start} onChange={(e) => setStart(e.target.value)} />
        </label>
        <label className="flex flex-col gap-1">
          Uker
          <Input type="number" min={1} max={12} value={weeks} onChange={(e) => setWeeks(Math.max(1, Number(e.target.value) || 1))} className="w-16" />
        </label>
        <fieldset className="flex flex-col gap-1">
          <legend>Ukedager</legend>
          <div className="flex gap-1">
            {WEEKDAY_SHORT.map((d, i) => (
              <button
                key={d}
                type="button"
                onClick={() => setDays(days.includes(i) ? days.filter((x) => x !== i) : [...days, i])}
                className={`rounded px-2 py-1 ${days.includes(i) ? "bg-accent text-white" : "border border-line bg-surface"}`}
              >
                {d}
              </button>
            ))}
          </div>
        </fieldset>
      </div>
      <table className="mt-3 text-sm">
        <thead className="text-left text-foreground/60">
          <tr>
            <th className="px-1 font-medium">Skift</th>
            <th className="px-1 font-medium">Fra</th>
            <th className="px-1 font-medium">Til</th>
            {NEEDS_HEADERS.map((h) => (
              <th key={h} className="px-1 font-medium">{h}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          <tr>
            <td className="px-1 py-1">
              <Input value={template.name} onChange={(e) => setTemplate({ ...template, name: e.target.value })} />
            </td>
            <td className="px-1 py-1">
              <Input type="time" value={template.start_time ?? ""} onChange={(e) => setTemplate({ ...template, start_time: e.target.value || null })} />
            </td>
            <td className="px-1 py-1">
              <Input type="time" value={template.end_time ?? ""} onChange={(e) => setTemplate({ ...template, end_time: e.target.value || null })} />
            </td>
            <NeedsCells row={template} onChange={setTemplate} />
          </tr>
        </tbody>
      </table>
      <div className="mt-3 flex gap-2">
        <Button variant="primary" disabled={!days.length || !template.name.trim()} onClick={generate}>
          Legg til skift
        </Button>
        <Button variant="ghost" onClick={onClose}>Lukk</Button>
      </div>
    </div>
  );
}
