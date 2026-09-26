"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { cx } from "@/components/ui";

const LINKS = [
  { href: "/lordag", label: "Lørdagsjobb" },
  { href: "/skift", label: "Skiftplan" },
  { href: "/ko", label: "Kø" },
  { href: "/brukere", label: "Brukere" },
];

export function Nav() {
  const pathname = usePathname();
  return (
    <nav className="flex gap-1 overflow-x-auto">
      {LINKS.map(({ href, label }) => (
        <Link
          key={href}
          href={href}
          className={cx(
            "whitespace-nowrap rounded-md px-3 py-1.5 text-sm",
            pathname.startsWith(href) ? "bg-accent/15 font-medium text-accent" : "hover:bg-muted",
          )}
        >
          {label}
        </Link>
      ))}
    </nav>
  );
}
