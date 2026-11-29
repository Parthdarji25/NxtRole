"""The resume as a LaTeX file to open in Overleaf (D-009). Every piece of text is escaped,
so that no character in it is read as a command."""

from app.resume.schemas import ResumeText

SPECIAL = {
    "\\": r"\textbackslash{}",
    "&": r"\&",
    "%": r"\%",
    "$": r"\$",
    "#": r"\#",
    "_": r"\_",
    "{": r"\{",
    "}": r"\}",
    "~": r"\textasciitilde{}",
    "^": r"\textasciicircum{}",
    "<": r"\textless{}",
    ">": r"\textgreater{}",
    "|": r"\textbar{}",
    "₹": "Rs ",
}
SIZES = {"classic": "11pt", "compact": "10pt", "modern": "11pt"}
MARGINS = {"classic": "18mm", "compact": "14mm", "modern": "20mm"}


def escape(text: str) -> str:
    # One line of plain text: a new line could start a new paragraph or command.
    flat = " ".join(text.split())
    return "".join(SPECIAL.get(character, character) for character in flat)


def _section(title: str, items: list[str]) -> list[str]:
    if not items:
        return []
    return [
        rf"\section*{{{title}}}",
        r"\begin{itemize}",
        *[rf"  \item {escape(item)}" for item in items],
        r"\end{itemize}",
    ]


def render(body: ResumeText) -> str:
    contact = body.contact
    details = [contact.email, contact.phone, *contact.links]
    lines = [
        rf"\documentclass[{SIZES[body.template]},a4paper]{{article}}",
        r"\usepackage[T1]{fontenc}",
        r"\usepackage[utf8]{inputenc}",
        rf"\usepackage[margin={MARGINS[body.template]}]{{geometry}}",
        r"\usepackage{enumitem}",
        r"\setlist[itemize]{leftmargin=*,noitemsep}",
        r"\pagestyle{empty}",
        r"\begin{document}",
        rf"{{\LARGE\bfseries {escape(contact.name)}}}\\",
    ]
    if body.headline:
        lines.append(rf"{escape(body.headline)}\\")
    lines.append(" $\\cdot$ ".join(escape(d) for d in details if d))
    if body.summary:
        lines += [r"\section*{Summary}", escape(body.summary)]
    if body.skills:
        lines += [r"\section*{Skills}", ", ".join(escape(s) for s in body.skills)]
    if body.experience:
        lines.append(r"\section*{Experience}")
        for job in body.experience:
            where = ", ".join(escape(p) for p in (job.title, job.company) if p)
            lines.append(rf"\textbf{{{where}}} \hfill {escape(job.dates)}")
            if job.bullets:
                lines += [
                    r"\begin{itemize}",
                    *[rf"  \item {escape(b)}" for b in job.bullets],
                    r"\end{itemize}",
                ]
    lines += _section("Projects", body.projects)
    lines += _section("Education", body.education)
    lines += _section("Certifications", body.certifications)
    lines += [r"\end{document}", ""]
    return "\n".join(lines)
