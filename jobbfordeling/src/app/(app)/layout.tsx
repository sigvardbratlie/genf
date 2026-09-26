import { signOut } from "@/app/login/actions";
import { requireAdmin } from "@/lib/auth";
import { Nav } from "./Nav";

export default async function AppLayout({ children }: LayoutProps<"/">) {
  const { admin } = await requireAdmin();
  return (
    <>
      <header className="border-b border-line bg-surface">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center gap-x-6 gap-y-2 px-4 py-3">
          <span className="font-semibold">Jobbfordeling</span>
          <Nav />
          <form action={signOut} className="ml-auto flex items-center gap-3 text-sm text-foreground/60">
            {admin.name}
            <button className="hover:text-foreground hover:underline">Logg ut</button>
          </form>
        </div>
      </header>
      <main className="mx-auto w-full max-w-6xl flex-1 px-4 py-6">{children}</main>
    </>
  );
}
