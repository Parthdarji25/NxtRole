"use client";

import { AddCompany } from "./AddCompany";
import { useCompanies } from "./useCompanies";
import { WatchedCompanies } from "./WatchedCompanies";

/** Settings > Sources and memory: the watched companies, connected to the API. */
export function CompaniesContainer() {
  const companies = useCompanies();
  return (
    <>
      <WatchedCompanies
        watches={companies.list}
        onPause={companies.pause}
        onAlerts={companies.alerts}
        onRemove={companies.remove}
      />
      <AddCompany onFind={companies.find} onAdd={companies.add} />
    </>
  );
}
