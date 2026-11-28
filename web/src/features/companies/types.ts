/** The shapes the API sends about watched companies. */

export type Watch = {
  id: string;
  company_id: string;
  name: string;
  careers_url: string | null;
  /** Empty: no public job feed. */
  feed_kind: "greenhouse" | "lever" | "ashby" | null;
  alerts_on: boolean;
  paused: boolean;
  last_checked_at: string | null;
  problem: string | null;
  open_jobs: number | null;
  new_today: number;
};

export type Found = {
  name: string;
  /** The job board is already listed under this name, so it cannot be changed. */
  name_fixed: boolean;
  careers_url: string | null;
  steps: string[];
  feed: {
    kind: "greenhouse" | "lever" | "ashby";
    token: string;
    open_jobs: number;
    shown_jobs: number;
    sample_titles: string[];
  } | null;
};

export type NewWatch = {
  name: string;
  feed_kind: Watch["feed_kind"];
  feed_token: string | null;
  careers_url: string | null;
};

export const FEED_NAMES = { greenhouse: "Greenhouse", lever: "Lever", ashby: "Ashby" } as const;
