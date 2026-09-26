import Link from "next/link";
import { notFound } from "next/navigation";
import { Alert, PageTitle, SectionTitle } from "@/components/ui";
import { requireAdmin } from "@/lib/auth";
import { fetchApplications, fetchUpcomingWorkRequests } from "@/lib/bukcash";
import { fmtDate, fmtTime } from "@/lib/format";
import { loadMembers } from "@/lib/members";
import { ROLES, isRole, roleLabel } from "@/lib/roles";
import type { SubJob } from "@/lib/types";
import { AssignmentBoard } from "./AssignmentBoard";
import { JobEditor } from "./JobEditor";

export default async function SaturdayPage({ params }: PageProps<"/lordag/[id]">) {
  const { id } = await params;
  const { supabase } = await requireAdmin();
  const wr = (await fetchUpcomingWorkRequests()).find((r) => r.id === id);
  if (!wr) notFound();

  const [applications, members, jobsRes, assignmentsRes, previousRes] = await Promise.all([
    fetchApplications(id),
    loadMembers(supabase),
    supabase.from("sub_job").select("id, name, n_genf, n_hjelpementor, n_mentor").eq("work_request_id", id).order("sort_order"),
    supabase.from("sub_job_assignment").select("user_id, sub_job_id").eq("work_request_id", id),
    supabase
      .from("saturday_event")
      .select("work_request_id, title, event_date, sub_job!inner(id)")
      .neq("work_request_id", id)
      .order("event_date", { ascending: false })
      .limit(10),
  ]);
  const jobs = (jobsRes.data ?? []) as SubJob[];
  const assignment = new Map((assignmentsRes.data ?? []).map((a) => [a.user_id as string, a.sub_job_id as string | null]));
  const previous = (previousRes.data ?? []).map((e) => ({ id: e.work_request_id, label: `${fmtDate(e.event_date)} – ${e.title}` }));

  const memberById = new Map(members.map((m) => [m.id, m]));
  const signed = applications.flatMap((a) => memberById.get(a.user_id) ?? []);
  const outside = applications
    .filter((a) => !memberById.has(a.user_id))
    .map((a) => [a.user_first_name, a.user_last_name].filter(Boolean).join(" "));
  const nonWorkRoles = signed.filter((m) => !isRole(m.role));
  const roleCounts = Object.fromEntries(ROLES.map((r) => [r, signed.filter((m) => m.role === r).length]));

  const signedIds = new Set(signed.map((m) => m.id));
  const leftSinceAllocation = [...assignment.keys()].filter((u) => !signedIds.has(u)).length;

  return (
    <>
      <Link href="/lordag" className="text-sm text-foreground/60 hover:underline">← Alle jobber</Link>
      <PageTitle title={wr.title} subtitle={`${fmtDate(wr.desired_start_date)} ${fmtTime(wr.desired_start_time)}${wr.location ? ` · ${wr.location}` : ""}`}>
        <div className="text-right">
          <div className="text-3xl font-semibold">{applications.length}</div>
          <div className="text-sm text-foreground/60">
            påmeldte · {ROLES.map((r) => `${roleLabel(r)} ${roleCounts[r]}`).join(" · ")}
          </div>
        </div>
      </PageTitle>

      <div className="flex flex-col gap-2">
        {outside.length > 0 && (
          <Alert>Påmeldt, men ikke aktivt medlem (forelder/deaktivert) – blir ikke fordelt: {outside.join(", ")}</Alert>
        )}
        {nonWorkRoles.length > 0 && (
          <Alert tone="neutral">
            Utenfor Gen-F/Hjelpementor/Mentor (fordeles bare via «overskudd»):{" "}
            {nonWorkRoles.map((m) => `${m.name} (${roleLabel(m.role)})`).join(", ")}
          </Alert>
        )}
        {leftSinceAllocation > 0 && (
          <Alert tone="neutral">{leftSinceAllocation} person(er) har meldt seg av etter fordelingen og vises ikke.</Alert>
        )}
      </div>

      <SectionTitle>1. Jobber</SectionTitle>
      <JobEditor
        workRequestId={id}
        initialJobs={jobs}
        roleCounts={roleCounts}
        signedCount={signed.length}
        hasAllocation={assignment.size > 0}
        previous={previous}
      />

      <SectionTitle>2. Fordeling</SectionTitle>
      {assignment.size === 0 ? (
        <p className="text-foreground/60">Ingen fordeling ennå. Legg inn jobbene over og trykk «Fordel påmeldte».</p>
      ) : (
        <AssignmentBoard
          workRequestId={id}
          title={`${wr.title} – ${fmtDate(wr.desired_start_date)}`}
          jobs={jobs}
          people={signed.map((m) => ({
            id: m.id,
            name: m.name,
            role: m.role,
            phone: m.phone,
            jobId: assignment.get(m.id) ?? null,
            isNew: !assignment.has(m.id),
          }))}
        />
      )}
    </>
  );
}
