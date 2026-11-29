"""Names of common tools and skills, used to find them in text by code: the stack in job
posts, the keywords of a job, and skills a draft claims that the profile does not have."""

import re
from collections.abc import Iterable

# How each is written on screen. Words that are also ordinary English ("Go", "R") are left
# out unless written in a form that cannot be mistaken.
SKILLS: tuple[str, ...] = (
    "JavaScript", "TypeScript", "Python", "Java", "Kotlin", "Swift", "Golang", "Rust", "Ruby",
    "PHP", "Scala", "C++", "C#", ".NET", "HTML", "CSS", "SQL", "React", "React Native",
    "Next.js", "Angular", "Vue", "Svelte", "Redux", "Tailwind CSS", "Sass", "Webpack", "Vite",
    "Node.js", "Express", "NestJS", "Django", "Flask", "FastAPI", "Spring Boot", "Rails",
    "Laravel", "GraphQL", "REST APIs", "gRPC", "PostgreSQL", "MySQL", "MongoDB", "Redis",
    "Elasticsearch", "Cassandra", "DynamoDB", "Snowflake", "BigQuery", "Kafka", "RabbitMQ",
    "Spark", "Airflow", "dbt", "AWS", "Azure", "GCP", "Docker", "Kubernetes", "Terraform",
    "Ansible", "Jenkins", "GitHub Actions", "CI/CD", "Linux", "Git", "Jest", "Vitest",
    "Cypress", "Playwright", "Selenium", "Storybook", "Figma", "Accessibility", "Microservices",
    "System design", "Machine learning", "Deep learning", "PyTorch", "TensorFlow", "Pandas",
    "NumPy", "LLM", "Tableau", "Power BI", "Excel", "Android", "iOS", "Flutter", "Jira",
    "Agile", "Scrum",
)  # fmt: skip

# Other ways of writing the same thing.
ALIASES = {
    "JavaScript": ("ecmascript",),
    "Next.js": ("nextjs",),
    "Node.js": ("nodejs", "node js"),
    "Vue": ("vue.js", "vuejs"),
    "React": ("react.js", "reactjs"),
    "Golang": ("go lang",),
    "PostgreSQL": ("postgres",),
    "Kubernetes": ("k8s",),
    "REST APIs": ("rest api", "restful"),
    "GCP": ("google cloud",),
    "AWS": ("amazon web services",),
    "LLM": ("llms", "large language model", "large language models"),
}
# Too short or too common to match without their usual capitals.
CASED = frozenset({"Express", "Excel", "Spark", "Rails", "Swift", "Rust", "Agile", "Vite", "iOS"})


def _pattern(skill: str) -> re.Pattern[str]:
    names = (skill, *ALIASES.get(skill, ()))
    alternatives = "|".join(re.escape(name) for name in sorted(names, key=len, reverse=True))
    flags = 0 if skill in CASED else re.IGNORECASE
    return re.compile(rf"(?<![A-Za-z0-9_.#+])(?:{alternatives})(?![A-Za-z0-9_+#])", flags)


PATTERNS: dict[str, re.Pattern[str]] = {skill: _pattern(skill) for skill in SKILLS}


def found_in(text: str) -> list[str]:
    """The skills the text names, in the list's order."""
    return [skill for skill, pattern in PATTERNS.items() if pattern.search(text)]


def counted(texts: Iterable[str]) -> list[tuple[str, int]]:
    """How many of the texts name each skill, most often first."""
    totals: dict[str, int] = {}
    for text in texts:
        for skill in found_in(text):
            totals[skill] = totals.get(skill, 0) + 1
    return sorted(totals.items(), key=lambda pair: (-pair[1], pair[0]))
