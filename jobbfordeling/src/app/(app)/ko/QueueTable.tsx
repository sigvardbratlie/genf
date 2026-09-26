"use client";

import { useState } from "react";
import { Feedback } from "@/components/Feedback";
import { Badge, Button, Card, Input, cx } from "@/components/ui";
import { useAction } from "@/components/useAction";
import { useResettableState } from "@/components/useResettableState";
import { fmtDate } from "@/lib/format";
import { ROLES, roleLabel, type Role } from "@/lib/roles";
import { resetQueue, saveAdjustments } from "./actions";

interface Row {
  id: string;
  name: string;
  role: string;
  lockedShifts: number;
  adjustment: number;
  count: number;
  lastShiftDate: string;
}

export function QueueTable({ queue }: { queue: Row[] }) {
  const [role, setRole] = useState<Role>("genf");
  const [edits, setEdits] = useResettableState(queue, (): Record<string, number> => ({}));
  const { run, pending, result } = useAction();

  const rows = queue.filter((m) => m.role === role);
  const roundMin = rows.length ? Math.min(...rows.map((m) => m.count)) : 0;
  const waiting = rows.filter((m) => m.count === roundMin).length;
  const changed = Object.entries(edits).filter(([id, v]) => queue.find((m) => m.id === id)?.adjustment !== v);

  return (
    <Card>
      <div className="mb-4 flex flex-wrap items-center gap-2">
        {ROLES.map((r) => (
          <button
            key={r}
            onClick={() => setRole(r)}
            className={cx("rounded-md px-3 py-1.5 text-sm", r === role ? "bg-accent/15 font-medium text-accent" : "hover:bg-muted")}
          >
            {roleLabel(r)} ({queue.filter((m) => m.role === r).length})
          </button>
        ))}
        <span className="ml-auto text-sm text-foreground/60">
          {waiting} av {rows.length} venter fortsatt på skift i denne runden
        </span>
      </div>

      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead className="text-left text-foreground/60">
            <tr>
              <th className="px-2 pb-2 font-medium">#</th>
              <th className="px-2 pb-2 font-medium">Navn</th>
              <th className="px-2 pb-2 font-medium">Status</th>
              <th className="px-2 pb-2 text-right font-medium">Skift</th>
              <th className="px-2 pb-2 font-medium">Sist</th>
              <th className="px-2 pb-2 font-medium" title="Negativ flytter frem i køen, positiv flytter bak">Justering</th>
              <th className="px-2 pb-2 text-right font-medium">Køtall</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((m, i) => {
              const adjustment = edits[m.id] ?? m.adjustment;
              return (
                <tr key={m.id} className="border-t border-line">
                  <td className="px-2 py-1.5 text-foreground/50">{i + 1}</td>
                  <td className="px-2 py-1.5">{m.name}</td>
                  <td className="px-2 py-1.5">
                    {m.count === roundMin ? <Badge tone="accent">Venter</Badge> : <Badge tone="green">Har hatt</Badge>}
                  </td>
                  <td className="px-2 py-1.5 text-right">{m.lockedShifts}</td>
                  <td className="px-2 py-1.5 text-foreground/70">{fmtDate(m.lastShiftDate)}</td>
                  <td className="px-2 py-1">
                    <Input
                      type="number"
                      value={adjustment}
                      onChange={(e) => setEdits({ ...edits, [m.id]: Number(e.target.value) || 0 })}
                      className="w-20 text-right"
                    />
                  </td>
                  <td className="px-2 py-1.5 text-right font-medium">{m.lockedShifts + adjustment}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

      <div className="mt-4 flex flex-wrap items-center gap-3">
        <Button
          variant="primary"
          disabled={pending || !changed.length}
          onClick={() => run(() => saveAdjustments(changed.map(([userId, adjustment]) => ({ userId, adjustment }))))}
        >
          Lagre justeringer
        </Button>
        <Button
          variant="danger"
          disabled={pending}
          onClick={() => {
            if (confirm("Nullstille køen? Alle får køtall 0. Historikken i låste planer beholdes.")) run(resetQueue);
          }}
        >
          Nullstill kø
        </Button>
        <Feedback result={result} pending={pending} />
      </div>
    </Card>
  );
}
