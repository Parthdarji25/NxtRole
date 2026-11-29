/**
 * The accounts of the browser tests. They exist only in the throw-away test database, which
 * is built again for every run, and their password is new every time.
 */
export const EMAILS = {
  /** Used to look at screens. Nothing changes its data. */
  owner: "owner@example.com",
  /** Changed freely by the account tests. */
  editor: "editor@example.com",
  /** Signed out everywhere, given a new password and recovered. */
  careful: "careful@example.com",
  /** Each uploads a resume and changes a profile, so each test has its own. */
  "resume-desktop": "resume-desktop@example.com",
  "resume-phone": "resume-phone@example.com",
  "resume-files": "resume-files@example.com",
  /** Each watches a company and changes its jobs. */
  "jobs-desktop": "jobs-desktop@example.com",
  "jobs-phone": "jobs-phone@example.com",
  /** Today, alerts and the end of setup. */
  "today-desktop": "today-desktop@example.com",
  "today-phone": "today-phone@example.com",
  /** Each has one application sent eight days ago, then takes a card to an offer. */
  "pipeline-desktop": "pipeline-desktop@example.com",
  "pipeline-phone": "pipeline-phone@example.com",
  /** Each makes a pack and a resume, and prepares for an interview. */
  "studio-desktop": "studio-desktop@example.com",
  "studio-phone": "studio-phone@example.com",
  /** Each asks questions, imports contacts and makes an MCP token. */
  "ask-desktop": "ask-desktop@example.com",
  "ask-phone": "ask-phone@example.com",
  /** Each sets up the Gmail script and receives one job email. */
  "gmail-desktop": "gmail-desktop@example.com",
  "gmail-phone": "gmail-phone@example.com",
  /** One each for the account screen's pictures, so that each shows one device. */
  "desktop-light": "desktop-light@example.com",
  "desktop-dark": "desktop-dark@example.com",
  "phone-light": "phone-light@example.com",
  "phone-dark": "phone-dark@example.com",
} as const;

export type Account = keyof typeof EMAILS;

export const password = (): string => process.env.E2E_PASSWORD!;
export const recoveryCode = (): string => process.env.E2E_RECOVERY_CODE!;
