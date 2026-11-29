"""AI evaluations on recorded real answers (D-033). The build fails below target.

Recorded from Groq on 29 Nov 2026 over invented records and public job posts; the file names
say so. The live checks that made them are run by hand (docs/TESTING.md). Here the current
code grades the recordings again, so a change to the checking code is caught.
"""

import json
from pathlib import Path
from typing import Any

from app.agents import checks
from app.chat import agent
from tests.eval_cases import CASES
from tests.eval_packs import synthetic_facts

RECORDED = Path(__file__).resolve().parents[1] / "fixtures" / "ai_evals"
HYPHENS = dict.fromkeys(map(ord, "\u2010\u2011\u2012\u2013"), "-")
# Targets (docs/TESTING.md section 6).
RIGHT_TOOL = 18
RIGHT_ANSWERS = 18
# Result endings tacked on to lines that no fact states, found by reading these recordings.
TACKED_ON = ("ensuring", "enhancing", "turning", "focusing", "applying")


def recorded(name: str) -> list[dict[str, Any]]:
    [path] = RECORDED.glob(f"*_{name}*.json")
    found: list[dict[str, Any]] = json.loads(path.read_text(encoding="utf-8"))
    return found


def test_ask_chooses_the_right_tool() -> None:
    answers = {each["question"]: each for each in recorded("ask")}
    right = 0
    for question, wanted, _, _ in CASES:
        used = set(answers[question]["tools"])
        right += bool(wanted & used) and (wanted == {"propose"} or "propose" not in used)

    assert len(answers) == len(CASES) == 20
    assert right >= RIGHT_TOOL


def test_ask_answers_state_the_facts_with_a_source() -> None:
    answers = {each["question"]: each for each in recorded("ask")}
    right = []
    for question, _, words, needs_source in CASES:
        text = agent.tidy(answers[question]["answer"] or "")
        folded = text.casefold().translate(HYPHENS)
        facts = all(any(word in folded for word in group) for group in words)
        source = bool(agent.CITED.search(text)) or not needs_source
        right.append(facts and source)

    assert sum(right) >= RIGHT_ANSWERS, [c[0] for c, ok in zip(CASES, right, strict=True) if not ok]


def pack_lines() -> tuple[list[str], list[str], list[str]]:
    """The recorded resume lines and letter parts, and the facts they were written from."""
    facts = [checks.fact_line(fact) for fact in synthetic_facts()]
    made = [each for each in recorded("packs") if "error" not in each]
    bullets = [line for each in made for line in each["bullets"]]
    letters = [each[part] for each in made for part in ("note", "why_role")]
    assert len(made) == 20
    return bullets, letters, facts


def test_no_recorded_pack_line_states_an_unknown_skill_or_number() -> None:
    bullets, letters, facts = pack_lines()

    found = {
        line: problems
        for line in [*bullets, *letters]
        if (problems := checks.problems(line, facts))
    }

    assert found == {}


def test_tacked_on_results_in_recorded_lines_are_caught() -> None:
    bullets, _, facts = pack_lines()
    padded = [line for line in bullets if any(f", {word} " in line for word in TACKED_ON)]

    missed = [line for line in padded if not checks.padding(line, facts)]

    assert padded and missed == []
