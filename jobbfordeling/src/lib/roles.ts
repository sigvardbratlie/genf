export const ROLES = ["genf", "hjelpementor", "mentor"] as const;
export type Role = (typeof ROLES)[number];

export const ROLE_LABELS: Record<string, string> = {
  genf: "Gen-F",
  hjelpementor: "Hjelpementor",
  mentor: "Mentor",
  u13: "U13",
  unknown: "Ukjent",
};

export function roleLabel(role: string): string {
  return ROLE_LABELS[role] ?? role;
}

export function isRole(value: string): value is Role {
  return (ROLES as readonly string[]).includes(value);
}

/**
 * Rolle ut fra fødselsdato og inneværende sesong (aug–jul).
 * Samme regel som `DatabaseModule.apply_current_role` i dashboardet.
 */
export function currentRole(birthDate: string | null | undefined, today = new Date()): string {
  if (!birthDate) return "unknown";
  const birth = new Date(birthDate);
  if (Number.isNaN(birth.getTime())) return "unknown";

  const ageYears = (today.getTime() - birth.getTime()) / (365.25 * 24 * 3600 * 1000);
  if (ageYears < 13) return "u13";

  const seasonEnd = today.getMonth() >= 7 ? today.getFullYear() + 1 : today.getFullYear();
  const diff = seasonEnd - birth.getFullYear();
  if (diff < 14) return "u13";
  if (diff <= 16) return "genf";
  if (diff <= 18) return "hjelpementor";
  return "mentor";
}
