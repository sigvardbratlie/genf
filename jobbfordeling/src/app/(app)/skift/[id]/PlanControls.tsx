"use client";

import { Feedback } from "@/components/Feedback";
import { Button } from "@/components/ui";
import { useAction } from "@/components/useAction";
import { deletePlan, setLocked } from "./actions";

export function PlanControls({ planId, locked, hasAllocation }: { planId: string; locked: boolean; hasAllocation: boolean }) {
  const { run, pending, result } = useAction();

  return (
    <div className="flex flex-wrap items-center gap-2">
      <Feedback result={result} pending={pending} />
      {locked ? (
        <Button
          disabled={pending}
          onClick={() => {
            if (confirm("Låse opp? Skiftene i planen teller da ikke i køen før du låser igjen.")) run(() => setLocked(planId, false));
          }}
        >
          Lås opp
        </Button>
      ) : (
        <Button
          variant="primary"
          disabled={pending || !hasAllocation}
          title="Når planen er låst teller skiftene i køen, så de som fikk skift nå havner bakerst."
          onClick={() => run(() => setLocked(planId, true))}
        >
          Lås og oppdater kø
        </Button>
      )}
      <Button
        variant="danger"
        disabled={pending}
        onClick={() => {
          if (confirm("Slette planen og alle skift i den? Er den låst, fjernes skiftene også fra køen.")) {
            run(() => deletePlan(planId));
          }
        }}
      >
        Slett
      </Button>
    </div>
  );
}
