"""Income tax and pay in hand (FR-116), against examples worked out by hand. E-40."""

from datetime import date

import pytest

from app.offers import tax


def _table() -> tax.Table:
    found = tax.table_for(date(2026, 11, 29))
    assert found is not None
    return found


TABLE = _table()


def test_19_lakh_fixed_gives_134325_in_hand_with_pf_on_full_basic() -> None:
    # Taxable 19,00,000 - 75,000 = 18,25,000.
    # Tax: 5% of 4L (20,000) + 10% of 4L (40,000) + 15% of 4L (60,000)
    #      + 20% of 2,25,000 (45,000) = 1,65,000; with 4% cess 1,71,600 a year, 14,300 a month.
    # PF: 12% of basic 9,50,000 = 1,14,000 a year, 9,500 a month.
    # In hand: 1,58,333 - 14,300 - 9,500 - 208 = 1,34,325.
    assert tax.yearly_tax(1_900_000, TABLE) == 171_600
    month = tax.monthly(1_900_000, TABLE, basic_percent=50, pf_capped=False, professional_tax=2_500)
    assert month == tax.InHand(158_333, 14_300, 9_500, 208, 134_325)


def test_19_lakh_with_pf_on_the_15000_cap_gives_142025_in_hand() -> None:
    # PF: 12% of 15,000 = 1,800. In hand: 1,58,333 - 14,300 - 1,800 - 208 = 1,42,025.
    month = tax.monthly(1_900_000, TABLE, basic_percent=50, pf_capped=True, professional_tax=2_500)
    assert (month.provident_fund, month.in_hand) == (1_800, 142_025)


@pytest.mark.parametrize(
    ("salary", "expected"),
    [
        # Up to 12,75,000 the rebate leaves nothing to pay.
        (0, 0),
        (1_275_000, 0),
        # Marginal relief: taxable 12,25,000, tax limited to the 25,000 above 12L, + cess.
        (1_300_000, 26_000),
        # Relief has run out: taxable 12,70,588 + 5,000; slab tax 71,338 + cess.
        (1_350_588, 74_192),
        # Taxable exactly 50L: 10,80,000 + cess, no surcharge.
        (5_075_000, 1_123_200),
        # Just over 50L, surcharge limited to the extra income: (10,80,000 + 25,000) + cess.
        (5_100_000, 1_149_200),
        # Taxable 99,25,000: slab 25,57,500, 10% surcharge, cess.
        (10_000_000, 2_925_780),
    ],
)
def test_yearly_tax(salary: int, expected: int) -> None:
    assert tax.yearly_tax(salary, TABLE) == expected


def test_tax_never_falls_as_salary_rises() -> None:
    taxes = [tax.yearly_tax(salary, TABLE) for salary in range(1_200_000, 25_000_000, 25_000)]
    assert taxes == sorted(taxes)


def test_a_small_salary_pays_pf_on_its_own_basic_even_when_capped() -> None:
    month = tax.monthly(240_000, TABLE, basic_percent=50, pf_capped=True, professional_tax=0)

    assert (month.provident_fund, month.in_hand) == (1_200, 18_800)


@pytest.mark.parametrize(
    ("on", "year"),
    [
        (date(2026, 3, 31), "2025-26"),
        (date(2026, 4, 1), "2026-27"),
        (date(2027, 3, 31), "2026-27"),
        (date(2099, 12, 1), "2099-00"),
    ],
)
def test_the_financial_year_starts_in_april(on: date, year: str) -> None:
    assert tax.financial_year(on) == year


def test_a_year_without_a_table_has_none() -> None:
    assert tax.table_for(date(2027, 4, 1)) is None


def test_every_table_names_its_sources_and_has_rising_slabs() -> None:
    for table in tax.tables():
        tops = [slab.up_to for slab in table.slabs]
        assert tops[-1] is None
        assert tops[:-1] == sorted(top for top in tops[:-1] if top is not None)
        data = (tax.FOLDER / f"{table.financial_year}.json").read_text(encoding="utf-8")
        assert '"sources"' in data
        assert "https://" in data
