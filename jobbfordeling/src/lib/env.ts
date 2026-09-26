function required(name: string, value: string | undefined): string {
  if (!value) throw new Error(`Mangler miljøvariabel ${name} (se .env.example)`);
  return value;
}

/** Offentlige verdier for appens eget Supabase-prosjekt. */
export const env = {
  get supabaseUrl() {
    return required("NEXT_PUBLIC_SUPABASE_URL", process.env.NEXT_PUBLIC_SUPABASE_URL);
  },
  get supabaseKey() {
    return required("NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY", process.env.NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY);
  },
};
