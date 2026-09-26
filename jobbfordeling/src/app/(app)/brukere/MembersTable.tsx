"use client";

import { useState } from "react";
import { Feedback } from "@/components/Feedback";
import { Button, Card, Input, cx } from "@/components/ui";
import { useAction } from "@/components/useAction";
import { useResettableState } from "@/components/useResettableState";
import { ROLES, roleLabel } from "@/lib/roles";
import { saveMemberSettings } from "./actions";

interface Row {
  id: string;
  name: string;
  role: string;
  age: number | null;
  inShiftQueue: boolean;
  note: string;
}

const ALL_ROLES = [...ROLES, "u13", "unknown"];

export function MembersTable({ members }: { members: Row[] }) {
  const [roles, setRoles] = useState<string[]>([...ROLES]);
  const [query, setQuery] = useState("");
  const [edits, setEdits] = useResettableState(members, (): Record<string, Row> => ({}));
  const { run, pending, result } = useAction();

  const rows = members
    .filter((m) => roles.includes(m.role) && m.name.toLowerCase().includes(query.trim().toLowerCase()))
    .map((m) => edits[m.id] ?? m);
  const original = new Map(members.map((m) => [m.id, m]));
  const changed = Object.values(edits).filter((e) => {
    const o = original.get(e.id)!;
    return o.inShiftQueue !== e.inShiftQueue || o.note !== e.note;
  });
  const edit = (row: Row) => setEdits({ ...edits, [row.id]: row });

  return (
    <Card>
      <div className="mb-4 flex flex-wrap items-center gap-2">
        {ALL_ROLES.map((r) => (
          <button
            key={r}
            onClick={() => setRoles(roles.includes(r) ? roles.filter((x) => x !== r) : [...roles, r])}
            className={cx("rounded-md px-3 py-1 text-sm", roles.includes(r) ? "bg-accent/15 font-medium text-accent" : "border border-line")}
          >
            {roleLabel(r)} ({members.filter((m) => m.role === r).length})
          </button>
        ))}
        <Input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Søk …" className="ml-auto" />
      </div>

      <div className="max-h-[65vh] overflow-auto">
        <table className="w-full text-sm">
          <thead className="sticky top-0 bg-surface text-left text-foreground/60">
            <tr>
              <th className="px-2 pb-2 font-medium">Navn</th>
              <th className="px-2 pb-2 font-medium">Rolle</th>
              <th className="px-2 pb-2 text-right font-medium">Alder</th>
              <th className="px-2 pb-2 font-medium">I skiftkø</th>
              <th className="px-2 pb-2 font-medium">Notat</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((m) => (
              <tr key={m.id} className="border-t border-line">
                <td className="px-2 py-1.5">{m.name}</td>
                <td className="px-2 py-1.5 text-foreground/70">{roleLabel(m.role)}</td>
                <td className="px-2 py-1.5 text-right text-foreground/70">{m.age ?? ""}</td>
                <td className="px-2 py-1.5">
                  <input
                    type="checkbox"
                    aria-label={`${m.name} i skiftkø`}
                    checked={m.inShiftQueue}
                    onChange={(e) => edit({ ...m, inShiftQueue: e.target.checked })}
                  />
                </td>
                <td className="px-2 py-1">
                  <Input value={m.note} onChange={(e) => edit({ ...m, note: e.target.value })} className="w-full min-w-40" />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div className="mt-4 flex items-center gap-3">
        <Button
          variant="primary"
          disabled={pending || !changed.length}
          onClick={() => run(() => saveMemberSettings(changed.map((c) => ({ userId: c.id, inShiftQueue: c.inShiftQueue, note: c.note }))))}
        >
          Lagre {changed.length ? `(${changed.length})` : ""}
        </Button>
        <Feedback result={result} pending={pending} />
      </div>
    </Card>
  );
}
