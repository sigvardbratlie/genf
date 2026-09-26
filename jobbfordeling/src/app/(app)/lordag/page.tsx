import Link from "next/link";
import { Badge, Card, PageTitle } from "@/components/ui";
import { requireAdmin } from "@/lib/auth";
import { fetchUpcomingWorkRequests } from "@/lib/bukcash";
import { fmtDate, fmtTime, todayIso } from "@/lib/format";

export default async function SaturdayListPage() {
  const { supabase } = await requireAdmin();
  const [requests, { data: events }] = await Promise.all([
    fetchUpcomingWorkRequests(),
    supabase.from("saturday_event").select("work_request_id, allocated_at"),
  ]);
  const allocated = new Set((events ?? []).filter((e) => e.allocated_at).map((e) => e.work_request_id));
  const today = todayIso();

  return (
    <>
      <PageTitle title="Lørdagsjobb" subtitle="Velg en jobb fra buk.cash for å dele de påmeldte på under-jobber." />
      {!requests.length && <p className="text-foreground/60">Fant ingen kommende jobber i buk.cash.</p>}
      <div className="grid gap-3 sm:grid-cols-2">
        {requests.map((r) => (
          <Link key={r.id} href={`/lordag/${r.id}`}>
            <Card className={`h-full transition-colors hover:border-accent ${r.desired_start_date < today ? "opacity-60" : ""}`}>
              <div className="mb-1 flex items-center gap-2 text-sm text-foreground/60">
                {fmtDate(r.desired_start_date)} {fmtTime(r.desired_start_time)}
                {allocated.has(r.id) && <Badge tone="green">Fordelt</Badge>}
              </div>
              <div className="font-medium">{r.title}</div>
              {r.location && <div className="text-sm text-foreground/60">{r.location}</div>}
            </Card>
          </Link>
        ))}
      </div>
    </>
  );
}
