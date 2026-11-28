/** A job's facts in words. What a posting does not say is shown as not stated (FR-043). */
import type { JobItem } from "./types";

const LAKH = 100_000;
const HOUR = 3_600_000;

const lakhs = (rupees: number) => String(Math.round((rupees / LAKH) * 100) / 100);

export function salaryWords(
  job: Pick<JobItem, "salary_min_inr" | "salary_max_inr" | "salary_text">,
): string {
  const { salary_min_inr: low, salary_max_inr: high } = job;
  if (low !== null && high !== null) {
    return low === high ? `₹${lakhs(low)} L` : `₹${lakhs(low)}–${lakhs(high)} L`;
  }
  if (high !== null) return `Up to ₹${lakhs(high)} L`;
  if (low !== null) return `From ₹${lakhs(low)} L`;
  // Other currencies are shown as written.
  return job.salary_text ?? "Salary not stated";
}

export function experienceWords(job: Pick<JobItem, "experience_min" | "experience_max">): string {
  const { experience_min: low, experience_max: high } = job;
  if (low === null) return "Experience not stated";
  if (low === 0 && high === 0) return "Freshers";
  if (high === null) return `${low}+ yrs`;
  return `${low}–${high} yrs`;
}

export function placeWords(job: Pick<JobItem, "city" | "location" | "remote_type">): string {
  if (job.remote_type === "remote") return job.city ? `Remote · ${job.city}` : "Remote";
  const place = job.city ?? job.location;
  if (!place) return "Location not stated";
  const how = job.remote_type === "hybrid" ? ", hybrid" : "";
  return `${place}${how}`;
}

/** "3 h ago", "yesterday", "12 days ago". */
export function ageWords(since: string, now: Date): string {
  const hours = Math.floor((now.getTime() - new Date(since).getTime()) / HOUR);
  if (hours < 1) return "just now";
  if (hours < 24) return `${hours} h ago`;
  const days = Math.floor(hours / 24);
  return days === 1 ? "yesterday" : `${days} days ago`;
}

/** When it was posted, or when NxtRole first saw it if the source gives no date. */
export function postedWords(job: Pick<JobItem, "posted_at" | "first_seen_at">, now: Date): string {
  return job.posted_at
    ? `Posted ${ageWords(job.posted_at, now)}`
    : `Found ${ageWords(job.first_seen_at, now)}`;
}

export function sourceWords(job: Pick<JobItem, "sources" | "added_by_you">): string {
  if (job.added_by_you) return "Added by you";
  return job.sources.join(" and ") || "Job board";
}
