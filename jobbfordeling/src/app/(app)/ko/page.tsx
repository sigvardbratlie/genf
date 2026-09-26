import { PageTitle } from "@/components/ui";
import { requireAdmin } from "@/lib/auth";
import { loadMembers, loadQueue } from "@/lib/members";
import { QueueTable } from "./QueueTable";

export default async function QueuePage() {
  const { supabase } = await requireAdmin();
  const queue = await loadQueue(supabase, await loadMembers(supabase));

  return (
    <>
      <PageTitle
        title="Kø"
        subtitle="Færrest skift trekkes først. Ved likt antall går den som har ventet lengst foran, resten stokkes tilfeldig. Kun låste planer teller."
      />
      <QueueTable
        queue={queue.map((m) => ({
          id: m.id,
          name: m.name,
          role: m.role,
          lockedShifts: m.lockedShifts,
          adjustment: m.adjustment,
          count: m.count,
          lastShiftDate: m.lastShiftDate,
        }))}
      />
    </>
  );
}
