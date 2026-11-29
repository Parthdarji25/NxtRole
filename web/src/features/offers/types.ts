/** The shapes the API sends about an offer. */
import type { Offer } from "@/features/pipeline/types";

export type Clause = {
  name: string;
  quote: string;
  plain: string;
  tag: "ask_hr" | "good_to_know";
};

export type Letter = {
  status: "done" | "waiting";
  clauses: Clause[];
  questions: string[];
  problem: string | null;
};

export type Assumptions = { basic_percent: number; pf_capped: boolean; professional_tax: number };

export type OfferCheck = {
  application_id: string;
  version: number;
  company: string;
  role: string;
  stage: string;
  offer: Offer;
  days_left: number;
  parts: { name: string; when: string; rupees: number; up_to: boolean }[];
  total: number;
  certain: number;
  estimate: {
    financial_year: string;
    monthly: {
      gross: number;
      income_tax: number;
      provident_fund: number;
      professional_tax: number;
      in_hand: number;
    } | null;
    problem: string | null;
  };
  assumptions: Assumptions;
  letter: Letter | null;
  others: { application_id: string; company: string }[];
  can_read_letter: boolean;
};
