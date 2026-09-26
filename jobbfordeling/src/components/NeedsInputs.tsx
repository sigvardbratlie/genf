"use client";

import { ROLES, roleLabel } from "@/lib/roles";
import type { Needs } from "@/lib/types";
import { Input } from "./ui";

/** Tre tallfelt (Gen-F / Hjelpementor / Mentor) som tabellceller. */
export function NeedsCells<T extends Needs>({
  row,
  onChange,
  disabled,
}: {
  row: T;
  onChange: (row: T) => void;
  disabled?: boolean;
}) {
  return (
    <>
      {ROLES.map((role) => (
        <td key={role} className="px-1 py-1">
          <Input
            type="number"
            min={0}
            aria-label={roleLabel(role)}
            value={row[`n_${role}`]}
            disabled={disabled}
            onChange={(e) => onChange({ ...row, [`n_${role}`]: Math.max(0, Number(e.target.value) || 0) })}
            className="w-16 text-right"
          />
        </td>
      ))}
    </>
  );
}

export const NEEDS_HEADERS = ROLES.map(roleLabel);
