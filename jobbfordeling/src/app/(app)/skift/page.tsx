import Link from "next/link";
import { Badge, Button, Card, Input, PageTitle } from "@/components/ui";
import { requireAdmin } from "@/lib/auth";
import { fmtDate } from "@/lib/format";
import { createPlan } from "./actions";

export default async function PlansPage() {
  const { supabase } = await requireAdmin();
  const { data } = await supabase
    .from("shift_plan")
    .select("id, name, locked_at, created_at, shift(shift_date)")
    .order("created_at", { ascending: false });

  const plans = (data ?? []).map((p) => {
    const dates = (p.shift as { shift_date: string }[]).map((s) => s.shift_date).sort();
    return { ...p, count: dates.length, first: dates[0], last: dates.at(-1) };
  });

  return (
    <>
      <PageTitle title="Skiftplan" subtitle="Lag skift for noen uker om gangen og fordel dem fra køen.">
        <form action={createPlan} className="flex gap-2">
          <Input name="name" placeholder="Navn, f.eks. Oktober" required />
          <Button variant="primary">+ Ny plan</Button>
        </form>
      </PageTitle>
      {!plans.length && <p className="text-foreground/60">Ingen skiftplaner ennå.</p>}
      <div className="grid gap-3 sm:grid-cols-2">
        {plans.map((p) => (
          <Link key={p.id} href={`/skift/${p.id}`}>
            <Card className="h-full transition-colors hover:border-accent">
              <div className="mb-1 flex items-center gap-2">
                <span className="font-medium">{p.name}</span>
                {p.locked_at ? <Badge tone="green">Låst</Badge> : <Badge>Utkast</Badge>}
              </div>
              <div className="text-sm text-foreground/60">
                {p.count ? `${p.count} skift · ${fmtDate(p.first)} – ${fmtDate(p.last)}` : "Ingen skift ennå"}
              </div>
            </Card>
          </Link>
        ))}
      </div>
    </>
  );
}
