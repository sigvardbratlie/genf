"use client";

import { useState } from "react";
import { Feedback } from "@/components/Feedback";
import { NEEDS_HEADERS, NeedsCells } from "@/components/NeedsInputs";
import { Button, Card, Input, Select } from "@/components/ui";
import { useAction } from "@/components/useAction";
import { useResettableState } from "@/components/useResettableState";
import { ROLES, roleLabel } from "@/lib/roles";
import type { SubJob } from "@/lib/types";
import { allocate, copyJobs, saveJobs } from "./actions";

const emptyJob = (): SubJob => ({ id: crypto.randomUUID(), name: "", n_genf: 0, n_hjelpementor: 0, n_mentor: 0 });

export function JobEditor({
  workRequestId,
  initialJobs,
  roleCounts,
  signedCount,
  hasAllocation,
  previous,
}: {
  workRequestId: string;
  initialJobs: SubJob[];
  roleCounts: Record<string, number>;
  signedCount: number;
  hasAllocation: boolean;
  previous: { id: string; label: string }[];
}) {
  const [jobs, setJobs] = useResettableState(initialJobs, (j): SubJob[] => (j.length ? j : [emptyJob()]));
  const [allowSubstitutes, setAllowSubstitutes] = useState(true);
  const [fillRemaining, setFillRemaining] = useState(true);
  const [copyFrom, setCopyFrom] = useState(previous[0]?.id ?? "");
  const { run, pending, result } = useAction();

  const update = (i: number, job: SubJob) => setJobs(jobs.map((j, k) => (k === i ? job : j)));
  const named = jobs.filter((j) => j.name.trim());
  const dirty = JSON.stringify(named) !== JSON.stringify(initialJobs);
  const planned = Object.fromEntries(ROLES.map((r) => [r, named.reduce((sum, j) => sum + j[`n_${r}`], 0)]));
  const totalPlanned = ROLES.reduce((sum, r) => sum + planned[r], 0);

  const onAllocate = () => {
    if (hasAllocation && !confirm("Dette overskriver dagens fordeling, også manuelle flyttinger. Fortsette?")) return;
    run(() => allocate(workRequestId, named, { allowSubstitutes, fillRemaining }));
  };

  return (
    <Card>
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead className="text-left text-foreground/60">
            <tr>
              <th className="px-1 pb-2 font-medium">Jobb</th>
              {NEEDS_HEADERS.map((h) => (
                <th key={h} className="px-1 pb-2 font-medium">{h}</th>
              ))}
              <th />
            </tr>
          </thead>
          <tbody>
            {jobs.map((job, i) => (
              <tr key={job.id}>
                <td className="px-1 py-1">
                  <Input
                    value={job.name}
                    placeholder="F.eks. Rigg"
                    onChange={(e) => update(i, { ...job, name: e.target.value })}
                    className="w-full min-w-40"
                  />
                </td>
                <NeedsCells row={job} onChange={(row) => update(i, row)} />
                <td className="px-1 py-1 text-right">
                  <Button variant="ghost" aria-label="Fjern jobb" onClick={() => setJobs(jobs.filter((_, k) => k !== i))}>
                    ✕
                  </Button>
                </td>
              </tr>
            ))}
          </tbody>
          <tfoot className="text-foreground/60">
            <tr>
              <td className="px-1 pt-2">Plasser / påmeldte</td>
              {ROLES.map((r) => (
                <td key={r} className={`px-3 pt-2 ${planned[r] > roleCounts[r] ? "text-red-600 dark:text-red-400" : ""}`}>
                  {planned[r]} / {roleCounts[r]}
                </td>
              ))}
              <td className="whitespace-nowrap px-1 pt-2 text-right">
                Totalt {totalPlanned} / {signedCount}
              </td>
            </tr>
          </tfoot>
        </table>
      </div>

      <div className="mt-3 flex flex-wrap items-center gap-2">
        <Button onClick={() => setJobs([...jobs, emptyJob()])}>+ Legg til jobb</Button>
        {previous.length > 0 && (
          <div className="flex items-center gap-2">
            <Select value={copyFrom} onChange={(e) => setCopyFrom(e.target.value)} aria-label="Kopier fra">
              {previous.map((p) => (
                <option key={p.id} value={p.id}>{p.label}</option>
              ))}
            </Select>
            <Button
              disabled={pending || !copyFrom}
              onClick={() => {
                if (named.length && !confirm("Erstatte jobbene her med jobbene fra valgt lørdag?")) return;
                run(() => copyJobs(workRequestId, copyFrom));
              }}
            >
              Kopier jobber
            </Button>
          </div>
        )}
      </div>

      <div className="mt-4 flex flex-col gap-1 border-t border-line pt-4 text-sm">
        <label className="flex items-center gap-2">
          <input type="checkbox" checked={allowSubstitutes} onChange={(e) => setAllowSubstitutes(e.target.checked)} />
          Fyll tomme plasser med annen rolle
          <span className="text-foreground/50">(f.eks. mentor når det mangler {roleLabel("hjelpementor").toLowerCase()})</span>
        </label>
        <label className="flex items-center gap-2">
          <input type="checkbox" checked={fillRemaining} onChange={(e) => setFillRemaining(e.target.checked)} />
          Fordel overskudd jevnt på jobbene
          <span className="text-foreground/50">(alle påmeldte får en jobb)</span>
        </label>
      </div>

      <div className="mt-4 flex flex-wrap items-center gap-3">
        <Button disabled={pending || !dirty} onClick={() => run(() => saveJobs(workRequestId, named))}>
          Lagre jobber
        </Button>
        <Button variant="primary" disabled={pending || !named.length || !signedCount} onClick={onAllocate}>
          {hasAllocation ? "Fordel på nytt" : "Fordel påmeldte"}
        </Button>
        {dirty && !pending && <span className="text-sm text-foreground/60">Ulagrede endringer</span>}
        <Feedback result={result} pending={pending} />
      </div>
    </Card>
  );
}
