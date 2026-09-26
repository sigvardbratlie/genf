const WEEKDAYS = ["søn", "man", "tir", "ons", "tor", "fre", "lør"];

/** "2026-09-26" -> "lør 26.09.2026" (uten tidssone-overraskelser). */
export function fmtDate(iso: string | null | undefined): string {
  if (!iso) return "";
  const [y, m, d] = iso.slice(0, 10).split("-").map(Number);
  const weekday = WEEKDAYS[new Date(Date.UTC(y, m - 1, d)).getUTCDay()];
  return `${weekday} ${String(d).padStart(2, "0")}.${String(m).padStart(2, "0")}.${y}`;
}

/** "17:00:00" -> "17:00" */
export function fmtTime(time: string | null | undefined): string {
  return time ? time.slice(0, 5) : "";
}

export function fmtTimeRange(start: string | null | undefined, end: string | null | undefined): string {
  if (!start && !end) return "";
  return [fmtTime(start), fmtTime(end)].filter(Boolean).join("–");
}

export function addDays(iso: string, days: number): string {
  const [y, m, d] = iso.split("-").map(Number);
  return new Date(Date.UTC(y, m - 1, d + days)).toISOString().slice(0, 10);
}

/** 0 = mandag … 6 = søndag */
export function weekdayIndex(iso: string): number {
  const [y, m, d] = iso.split("-").map(Number);
  return (new Date(Date.UTC(y, m - 1, d)).getUTCDay() + 6) % 7;
}

export const WEEKDAY_SHORT = ["man", "tir", "ons", "tor", "fre", "lør", "søn"];

export function todayIso(): string {
  return new Date().toISOString().slice(0, 10);
}

/** CSV med semikolon og BOM, så norsk Excel åpner den riktig. */
export function toCsv(rows: Record<string, string | number | null | undefined>[]): string {
  if (!rows.length) return "";
  const headers = Object.keys(rows[0]);
  const escape = (v: unknown) => {
    const s = v == null ? "" : String(v);
    return /[";\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
  };
  return "﻿" + [headers.join(";"), ...rows.map((r) => headers.map((h) => escape(r[h])).join(";"))].join("\n");
}
