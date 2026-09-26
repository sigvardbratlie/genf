import "server-only";
import { createClient, type SupabaseClient } from "@supabase/supabase-js";
import { cache } from "react";

/** Henting fra buk.cash (Supabase RPC med API-nøkkel) – samme API som dashboardet. */

export interface Profile {
  id: string;
  first_name: string | null;
  last_name: string | null;
  role: string; // admin | member | parent
  date_of_birth: string | null;
  deactivated_at: string | null;
  phone: string | null;
  email: string | null;
}

export interface WorkRequest {
  id: string;
  title: string;
  location: string | null;
  desired_start_date: string;
  desired_start_time: string | null;
  status: string;
  estimated_u16_workers: number | null;
  estimated_u18_workers: number | null;
  estimated_o18_workers: number | null;
}

export interface Application {
  user_id: string;
  user_first_name: string | null;
  user_last_name: string | null;
}

let client: SupabaseClient | undefined;

async function rpc<T>(fn: string, params: Record<string, unknown> = {}): Promise<T[]> {
  const { BUKCASH_SUPABASE_URL: url, BUKCASH_SUPABASE_ANON_KEY: key, BUKCASH_API_KEY: apiKey } = process.env;
  if (!url || !key || !apiKey) throw new Error("Mangler BUKCASH_* miljøvariabler (se .env.example)");
  client ??= createClient(url, key, { auth: { persistSession: false } });
  const { data, error } = await client.rpc(fn, { p_api_key: apiKey, ...params });
  if (error) throw new Error(`buk.cash ${fn}: ${error.message}`);
  return (data ?? []) as T[];
}

const isoDaysAgo = (days: number) => new Date(Date.now() - days * 86_400_000).toISOString().slice(0, 10);

export const fetchProfiles = cache(() => rpc<Profile>("get_profiles_with_api_key"));

/** Jobber fra en uke tilbake og fremover. p_from_date filtrerer på created_at, så vi henter bredt. */
export const fetchUpcomingWorkRequests = cache(async (): Promise<WorkRequest[]> => {
  const data = await rpc<WorkRequest>("get_work_requests_with_api_key", { p_from_date: isoDaysAgo(120) });
  const cutoff = isoDaysAgo(7);
  return data
    .filter((r) => r.desired_start_date >= cutoff && r.status !== "cancelled")
    .sort((a, b) => a.desired_start_date.localeCompare(b.desired_start_date));
});

export const fetchApplications = cache((workRequestId: string) =>
  rpc<Application>("get_job_applications_with_api_key", { p_work_request_id: workRequestId }),
);
