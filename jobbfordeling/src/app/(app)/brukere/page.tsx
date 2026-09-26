import { PageTitle } from "@/components/ui";
import { requireAdmin } from "@/lib/auth";
import { loadMembers } from "@/lib/members";
import { MembersTable } from "./MembersTable";

export default async function MembersPage() {
  const { supabase } = await requireAdmin();
  const members = await loadMembers(supabase);

  return (
    <>
      <PageTitle title="Brukere" subtitle="Hentes fra buk.cash. Skiftkø og notater lagres i jobbfordelingen." />
      <MembersTable
        members={members.map((m) => ({ id: m.id, name: m.name, role: m.role, age: m.age, inShiftQueue: m.inShiftQueue, note: m.note }))}
      />
    </>
  );
}
