"""Income tax on salary and the monthly pay in hand, worked out by code (FR-116).

The rates of each financial year are in `tax_tables/<year>.json`, with where each figure
came from. A new year needs a new file. The AI never computes money.
"""

import json
from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from pathlib import Path

FOLDER = Path(__file__).resolve().parent / "tax_tables"

# Employee provident fund: 12% of basic pay, which an employer may limit to 15,000 a month.
PF_PERCENT = 12
PF_MONTHLY_CAP = 15_000
# The most any state may charge as professional tax in a year (Constitution, Article 276).
PROFESSIONAL_TAX_MOST = 2_500


@dataclass(frozen=True)
class Slab:
    # None for the last slab, which has no top.
    up_to: int | None
    percent: int


@dataclass(frozen=True)
class Table:
    financial_year: str
    starts: date
    ends: date
    standard_deduction: int
    slabs: tuple[Slab, ...]
    rebate_up_to: int
    rebate_at_most: int
    # (taxable income above, percent of tax), lowest first.
    surcharge: tuple[tuple[int, int], ...]
    cess_percent: int


def _read(path: Path) -> Table:
    data = json.loads(path.read_text(encoding="utf-8"))
    return Table(
        financial_year=data["financial_year"],
        starts=date.fromisoformat(data["starts"]),
        ends=date.fromisoformat(data["ends"]),
        standard_deduction=data["standard_deduction"],
        slabs=tuple(Slab(each["up_to"], each["percent"]) for each in data["slabs"]),
        rebate_up_to=data["rebate"]["taxable_up_to"],
        rebate_at_most=data["rebate"]["at_most"],
        surcharge=tuple((each["above"], each["percent"]) for each in data["surcharge"]),
        cess_percent=data["cess_percent"],
    )


@lru_cache
def tables() -> tuple[Table, ...]:
    return tuple(_read(path) for path in sorted(FOLDER.glob("*.json")))


def financial_year(on: date) -> str:
    """India's year runs from April to March: 2026-27."""
    first = on.year if on.month >= 4 else on.year - 1
    return f"{first}-{(first + 1) % 100:02d}"


def table_for(on: date) -> Table | None:
    wanted = financial_year(on)
    return next((table for table in tables() if table.financial_year == wanted), None)


def _slab_tax(taxable: int, table: Table) -> float:
    tax = 0.0
    below = 0
    for slab in table.slabs:
        top = taxable if slab.up_to is None else min(taxable, slab.up_to)
        if top > below:
            tax += (top - below) * slab.percent / 100
        if slab.up_to is None or taxable <= slab.up_to:
            break
        below = slab.up_to
    return tax


def _before_surcharge(taxable: int, table: Table) -> float:
    tax = _slab_tax(taxable, table)
    if taxable <= table.rebate_up_to:
        return max(0.0, tax - table.rebate_at_most)
    # Marginal relief: just above the limit, the tax is never more than the extra income.
    return min(tax, taxable - table.rebate_up_to)


def _with_surcharge(taxable: int, table: Table) -> float:
    tax = _before_surcharge(taxable, table)
    percent = 0
    threshold = 0
    lower = 0
    for above, rate in table.surcharge:
        if taxable > above:
            lower, percent, threshold = percent, rate, above
    if not percent:
        return tax
    charged = tax * (100 + percent) / 100
    # Marginal relief again: crossing a threshold never costs more than the income over it.
    at_threshold = _before_surcharge(threshold, table) * (100 + lower) / 100
    return min(charged, at_threshold + (taxable - threshold))


def yearly_tax(salary: int, table: Table) -> int:
    """Income tax with surcharge and cess on a year's salary, in whole rupees."""
    taxable = max(0, salary - table.standard_deduction)
    return round(_with_surcharge(taxable, table) * (100 + table.cess_percent) / 100)


@dataclass(frozen=True)
class InHand:
    gross: int
    income_tax: int
    provident_fund: int
    professional_tax: int
    in_hand: int


def monthly(
    fixed: int, table: Table, *, basic_percent: int, pf_capped: bool, professional_tax: int
) -> InHand:
    """A month's pay in hand from the fixed pay of a year. Each line is rounded to a rupee
    and the total is their difference, so the lines on screen add up."""
    gross = round(fixed / 12)
    tax = round(yearly_tax(fixed, table) / 12)
    basic = fixed * basic_percent / 100 / 12
    if pf_capped:
        basic = min(basic, PF_MONTHLY_CAP)
    pf = round(basic * PF_PERCENT / 100)
    state_tax = round(professional_tax / 12)
    return InHand(gross, tax, pf, state_tax, gross - tax - pf - state_tax)
