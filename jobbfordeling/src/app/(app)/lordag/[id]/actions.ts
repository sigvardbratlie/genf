"use server";

import { refresh } from "next/cache";
import { allocateSaturday } from "@/lib/allocator";
import { requireAdmin } from "@/lib/auth";
import { fetchApplications, fetchUpcomingWorkRequests } from "@/lib/bukcash";
import { loadMembers, toPerson } from "@/lib/members";
import { ROLES } from "@/lib/roles";
import type { ActionResult, SubJob } from "@/lib/types";

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const count = (v: unknown) => Math.max(0, Math.min(500, Math.floor(Number(v) || 0)));

/** Validerer jobber fra klienten (server actions er åpne endepunkter). */
function cleanJobs(jobs: SubJob[]): SubJob[] | string {
  const cleaned = jobs
    .map((j) => ({
      id: UUID.test(j.id) ? j.id : crypto.randomUUID(),
      name: String(j.name ?? "").trim(),
      n_genf: count(j.n_genf),
      n_hjelpementor: count(j.n_hjelpementor),
      n_mentor: count(j.n_mentor),
    }))
    .filter((j) => j.name);
  const names = cleaned.map((j) => j.name.toLowerCase());
  const duplicate = names.find((n, i) => names.indexOf(n) !== i);
  if (duplicate) return `Jobbnavn må være unike («${duplicate}» finnes flere ganger).`;
  return cleaned;
}

async function saveJobsInternal(workRequestId: string, jobs: SubJob[]): Promise<ActionResult & { jobs?: SubJob[] }> {
  const { supabase } = await requireAdmin();
  const wr = (await fetchUpcomingWorkRequests()).find((r) => r.id === workRequestId);
  if (!wr) return { error: "Fant ikke jobben i buk.cash." };
  const cleaned = cleanJobs(jobs);
  if (typeof cleaned === "string") return { error: cleaned };

  const { error } = await supabase.rpc("save_sub_jobs", {
    p_work_request_id: workRequestId,
    p_title: wr.title,
    p_event_date: wr.desired_start_date,
    p_jobs: cleaned,
  });
  if (error) return { error: error.message };
  return { jobs: cleaned };
}

export async function saveJobs(workRequestId: string, jobs: SubJob[]): Promise<ActionResult> {
  const result = await saveJobsInternal(workRequestId, jobs);
  if (result.error) return result;
  refresh();
  return { message: "Jobbene er lagret." };
}

export async function copyJobs(workRequestId: string, sourceId: string): Promise<ActionResult> {
  const { supabase } = await requireAdmin();
  const { data, error } = await supabase
    .from("sub_job")
    .select("name, n_genf, n_hjelpementor, n_mentor")
    .eq("work_request_id", sourceId)
    .order("sort_order");
  if (error) return { error: error.message };
  const result = await saveJobsInternal(
    workRequestId,
    (data ?? []).map((j) => ({ ...j, id: crypto.randomUUID() })),
  );
  if (result.error) return result;
  refresh();
  return { message: `Kopierte ${data?.length ?? 0} jobber.` };
}

export async function allocate(
  workRequestId: string,
  jobs: SubJob[],
  options: { allowSubstitutes: boolean; fillRemaining: boolean },
): Promise<ActionResult> {
  const saved = await saveJobsInternal(workRequestId, jobs);
  if (saved.error || !saved.jobs) return saved;
  if (!saved.jobs.length) return { error: "Legg inn minst én jobb først." };

  const { supabase } = await requireAdmin();
  const [applications, members] = await Promise.all([fetchApplications(workRequestId), loadMembers(supabase)]);
  const signed = new Set(applications.map((a) => a.user_id));
  const people = members.filter((m) => signed.has(m.id)).map(toPerson);

  const result = allocateSaturday(
    people,
    saved.jobs.map((j) => ({ id: j.id, needs: { genf: j.n_genf, hjelpementor: j.n_hjelpementor, mentor: j.n_mentor } })),
    { allowSubstitutes: !!options.allowSubstitutes, fillRemaining: !!options.fillRemaining },
  );
  const assignments = [
    ...[...result.assigned].flatMap(([jobId, ps]) => ps.map((p) => ({ user_id: p.id, sub_job_id: jobId }))),
    ...result.unassigned.map((p) => ({ user_id: p.id, sub_job_id: null })),
  ];
  const { error } = await supabase.rpc("save_saturday_assignments", {
    p_work_request_id: workRequestId,
    p_assignments: assignments,
  });
  if (error) return { error: error.message };

  refresh();
  const missing = [...result.shortages.values()].reduce(
    (sum, s) => sum + ROLES.reduce((n, r) => n + (s[r] ?? 0), 0),
    0,
  );
  return {
    message:
      `Fordelte ${people.length - result.unassigned.length} av ${people.length}.` +
      (missing ? ` ${missing} plass(er) står tomme.` : ""),
  };
}

export async function moveMember(workRequestId: string, userId: string, subJobId: string | null): Promise<ActionResult> {
  const { supabase, admin } = await requireAdmin();
  if (!UUID.test(userId) || (subJobId && !UUID.test(subJobId))) return { error: "Ugyldig id." };
  const { error } = await supabase
    .from("sub_job_assignment")
    .upsert({ work_request_id: workRequestId, user_id: userId, sub_job_id: subJobId, assigned_at: new Date().toISOString(), assigned_by: admin.id });
  if (error) return { error: error.message };
  refresh();
  return {};
}
