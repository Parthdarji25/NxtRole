/** The resume as it prints: one column, plain headings, so that programs can read it. */
import { cn } from "@/lib/cn";

import type { ResumeBody, Template } from "./types";

const LOOKS: Record<Template, { page: string; heading: string }> = {
  classic: { page: "text-[13px] leading-snug", heading: "border-b border-black uppercase" },
  compact: { page: "text-[12px] leading-tight", heading: "border-b border-black" },
  modern: { page: "text-[13px] leading-relaxed", heading: "text-[#1a33b8]" },
};

function Part({
  title,
  look,
  children,
}: {
  title: string;
  look: string;
  children: React.ReactNode;
}) {
  return (
    <section className="flex flex-col gap-1 pt-3">
      <h3 className={cn("pb-0.5 text-[13px] font-bold tracking-wide", look)}>{title}</h3>
      {children}
    </section>
  );
}

const List = ({ items }: { items: string[] }) => (
  <ul className="list-disc pl-5">
    {items.map((item, index) => (
      <li key={index}>{item}</li>
    ))}
  </ul>
);

/** A white A4 page in both themes, because that is what is printed. */
export function ResumePreview({ body }: { body: ResumeBody }) {
  const { contact } = body;
  const look = LOOKS[body.template];
  return (
    <article
      aria-label="Resume preview"
      id="resume-page"
      className={cn(
        "mx-auto w-full max-w-[794px] rounded-sm border border-rule-2 bg-white px-8 py-9 text-black shadow-overlay",
        look.page,
      )}
    >
      <header className="flex flex-col gap-0.5">
        <h2 className="text-[24px] font-bold">{contact.name}</h2>
        {body.headline && <p>{body.headline}</p>}
        <p className="text-[12px] break-words">
          {[contact.email, contact.phone, ...contact.links].filter(Boolean).join(" · ")}
        </p>
      </header>
      {body.summary && (
        <Part title="Summary" look={look.heading}>
          <p>{body.summary}</p>
        </Part>
      )}
      {body.experience.length > 0 && (
        <Part title="Experience" look={look.heading}>
          {body.experience.map((job, index) => (
            <div key={index} className="flex flex-col pt-1">
              <div className="flex flex-wrap justify-between gap-2">
                <span className="font-bold">
                  {[job.title, job.company].filter(Boolean).join(", ")}
                </span>
                <span>{job.dates}</span>
              </div>
              <List items={job.bullets} />
            </div>
          ))}
        </Part>
      )}
      {body.projects.length > 0 && (
        <Part title="Projects" look={look.heading}>
          <List items={body.projects} />
        </Part>
      )}
      {body.skills.length > 0 && (
        <Part title="Skills" look={look.heading}>
          <p>{body.skills.join(", ")}</p>
        </Part>
      )}
      {body.education.length > 0 && (
        <Part title="Education" look={look.heading}>
          <List items={body.education} />
        </Part>
      )}
      {body.certifications.length > 0 && (
        <Part title="Certifications" look={look.heading}>
          <List items={body.certifications} />
        </Part>
      )}
    </article>
  );
}
