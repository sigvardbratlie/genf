import Link from "next/link";
import { notFound } from "next/navigation";
import { Alert, Badge, PageTitle, SectionTitle } from "@/components/ui";
import { requireAdmin } from "@/lib/auth";
import { loadMembers, loadQueue } from "@/lib/members";
import { ROLES, isRole } from "@/lib/roles";
import type { Shift } from "@/lib/types";
import { PlanControls } from "./PlanControls";
import { ShiftEditor } from "./ShiftEditor";
import { ShiftResult } from "./ShiftResult";
import { UnavailablePicker } from "./UnavailablePicker";

export default async function PlanPage({ params }: PageProps<"/skift/[id]">) {
  const { id } = await params;
  const { supabase } = await requireAdmin();

  const [{ data: plan }, shiftsRes, unavailableRes, members] = await Promise.all([
    supabase.from("shift_plan").select("id, name, locked_at").eq("id", id).maybeSingle(),
    supabase
      .from("shift")
      .select("id, shift_date, start_time, end_time, name, n_genf, n_hjelpementor, n_mentor")
      .eq("plan_id", id)
      .order("shift_date")
      .order("start_time", { nullsFirst: true })
      .order("name"),
    supabase.from("plan_unavailable").select("user_id").eq("plan_id", id),
    loadMembers(supabase),
  ]);
  if (!plan) notFound();

  const shifts = (shiftsRes.data ?? []) as Shift[];
  const { data: assignmentRows } = await supabase
    .from("shift_assignment")
    .select("shift_id, user_id, role")
    .in("shift_id", shifts.map((s) => s.id));
  const queue = await loadQueue(supabase, members);
  const locked = !!plan.locked_at;

  const unavailable = (unavailableRes.data ?? []).map((u) => u.user_id as string);
  const away = new Set(unavailable);
  const available = Object.fromEntries(ROLES.map((r) => [r, queue.filter((m) => m.role === r && !away.has(m.id)).length]));

  const memberById = new Map(members.map((m) => [m.id, m]));
  const assignments = (assignmentRows ?? []).map((a) => {
    const m = memberById.get(a.user_id);
    return {
      shiftId: a.shift_id as string,
      id: a.user_id as string,
      name: m?.name ?? "(ukjent bruker)",
      role: a.role as string,
      phone: m?.phone ?? null,
    };
  });

  return (
    <>
      <Link href="/skift" className="text-sm text-foreground/60 hover:underline">← Alle planer</Link>
      <PageTitle title={plan.name}>
        <div className="flex items-center gap-3">
          {locked ? <Badge tone="green">Låst – teller i køen</Badge> : <Badge>Utkast</Badge>}
          <PlanControls planId={id} locked={locked} hasAllocation={assignments.length > 0} />
        </div>
      </PageTitle>
      {locked && <Alert tone="neutral">Planen er låst og teller i køen. Lås opp for å endre skift eller fordeling.</Alert>}

      <SectionTitle>1. Skift</SectionTitle>
      <ShiftEditor
        planId={id}
        initialShifts={shifts}
        locked={locked}
        available={available}
        hasAllocation={assignments.length > 0}
      />

      <SectionTitle>2. Ikke tilgjengelig i perioden</SectionTitle>
      <UnavailablePicker
        planId={id}
        locked={locked}
        selected={unavailable}
        options={queue.map((m) => ({ id: m.id, name: m.name, role: m.role }))}
      />

      <SectionTitle>3. Fordeling</SectionTitle>
      {assignments.length === 0 ? (
        <p className="text-foreground/60">Ingen fordeling ennå. Legg inn skift og trykk «Fordel skift».</p>
      ) : (
        <ShiftResult
          planId={id}
          planName={plan.name}
          locked={locked}
          shifts={shifts}
          assignments={assignments}
          candidates={members
            .filter((m) => isRole(m.role))
            .map((m) => ({ id: m.id, name: m.name, role: m.role }))}
        />
      )}
    </>
  );
}
