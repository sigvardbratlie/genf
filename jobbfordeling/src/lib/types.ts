import type { Role } from "./roles";

export interface ActionResult {
  error?: string;
  message?: string;
}

export type Needs = Record<`n_${Role}`, number>;

export interface SubJob extends Needs {
  id: string;
  name: string;
}

export interface Shift extends Needs {
  id: string;
  shift_date: string;
  start_time: string | null;
  end_time: string | null;
  name: string;
}

/** Person slik klientkomponentene trenger den. */
export interface PersonView {
  id: string;
  name: string;
  role: string;
  phone?: string | null;
}
