"use client";

import { useState } from "react";
import { downloadText } from "@/components/download";
import { Feedback } from "@/components/Feedback";
import { Badge, Button, Card, Select } from "@/components/ui";
import { useAction } from "@/components/useAction";
import { toCsv } from "@/lib/format";
import { ROLES, roleLabel } from "@/lib/roles";
import type { PersonView, SubJob } from "@/lib/types";
import { moveMember } from "./actions";

type Person = PersonView & { jobId: string | null; isNew: boolean };

const UNASSIGNED = "";

export function AssignmentBoard({
  workRequestId,
  title,
  jobs,
  people,
}: {
  workRequestId: string;
  title: string;
  jobs: SubJob[];
  people: Person[];
}) {
  const { run, pending, result } = useAction();
  const [copied, setCopied] = useState(false);

  const jobName = new Map(jobs.map((j) => [j.id, j.name]));
  const columns: { id: string; name: string; job?: SubJob }[] = [
    ...jobs.map((j) => ({ id: j.id, name: j.name, job: j })),
    { id: UNASSIGNED, name: "Ikke fordelt" },
  ];
  const peopleIn = (id: string) =>
    people
      .filter((p) => (p.jobId ?? UNASSIGNED) === id)
      .sort((a, b) => a.role.localeCompare(b.role) || a.name.localeCompare(b.name, "nb"));

  const chatText = [
    title,
    "",
    ...columns.flatMap(({ id, name }) => {
      const ps = peopleIn(id);
      return ps.length ? [`*${name}* (${ps.length})`, ...ps.map((p) => `- ${p.name}`), ""] : [];
    }),
  ]
    .join("\n")
    .trim();

  const csv = () =>
    toCsv(
      columns.flatMap(({ id, name }) =>
        peopleIn(id).map((p) => ({ Jobb: name, Navn: p.name, Rolle: roleLabel(p.role), Telefon: p.phone ?? "" })),
      ),
    );

  const newcomers = people.filter((p) => p.isNew);

  return (
    <>
      {newcomers.length > 0 && (
        <p className="mb-3 text-sm text-amber-700 dark:text-amber-400">
          Påmeldt etter fordelingen (står under «Ikke fordelt»): {newcomers.map((p) => p.name).join(", ")}
        </p>
      )}
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
        {columns.map(({ id, name, job }) => {
          const ps = peopleIn(id);
          if (!job && !ps.length) return null;
          return (
            <Card key={id || "unassigned"} className={job ? "" : "border-dashed"}>
              <div className="mb-2 flex items-baseline justify-between">
                <span className="font-semibold">{name}</span>
                <span className="text-sm text-foreground/60">{ps.length}</span>
              </div>
              {job &&
                ROLES.map((role) => {
                  const missing = job[`n_${role}`] - ps.filter((p) => p.role === role).length;
                  return missing > 0 ? (
                    <Badge key={role} tone="red" className="mb-2 mr-1">
                      Mangler {missing} {roleLabel(role).toLowerCase()}
                    </Badge>
                  ) : null;
                })}
              <ul className="flex flex-col gap-1">
                {ps.map((p) => (
                  <li key={p.id} className="flex items-center justify-between gap-2 text-sm">
                    <span className="truncate">
                      {p.name} <span className="text-foreground/50">{roleLabel(p.role)}</span>
                    </span>
                    <Select
                      aria-label={`Flytt ${p.name}`}
                      value={p.jobId ?? UNASSIGNED}
                      disabled={pending}
                      onChange={(e) => run(() => moveMember(workRequestId, p.id, e.target.value || null))}
                      className="max-w-32 py-0.5 text-xs"
                    >
                      {columns.map((c) => (
                        <option key={c.id} value={c.id}>{c.id ? jobName.get(c.id) : "Ikke fordelt"}</option>
                      ))}
                    </Select>
                  </li>
                ))}
              </ul>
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
        <Button onClick={() => downloadText(csv(), `fordeling-${title.replace(/\W+/g, "-")}.csv`)}>Last ned (Excel/CSV)</Button>
        <Feedback result={result} pending={pending} />
      </div>
    </>
  );
}
