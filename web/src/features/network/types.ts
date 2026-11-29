/** The shapes the API sends about contacts. */

export type Person = {
  id: string;
  name: string;
  title: string;
  company: string;
  connected_on: string | null;
  profile_url: string;
  asked_at: string | null;
  version: number;
  draft: string;
  draft_job_id: string | null;
};

export type Match = {
  job_id: string;
  title: string;
  company: string;
  score: number | null;
  people: Person[];
  more: number;
};

export type Network = {
  total: number;
  imported_at: string | null;
  days_old: number | null;
  stale: boolean;
  asked: number;
  matches: Match[];
  no_one_at: string[];
};
