import type { ActionResult } from "@/lib/types";

export function Feedback({ result, pending }: { result: ActionResult; pending?: boolean }) {
  if (pending) return <span className="text-sm text-foreground/60">Jobber …</span>;
  if (result.error) return <span className="text-sm text-red-600 dark:text-red-400">{result.error}</span>;
  if (result.message) return <span className="text-sm text-green-700 dark:text-green-400">{result.message}</span>;
  return null;
}
