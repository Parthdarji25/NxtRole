"""Small rules of Ask NxtRole."""

import pytest

from app.chat import agent


@pytest.mark.parametrize(
    ("written", "shown"),
    [
        ("Applied [S2].", "Applied [S2]."),
        ("Applied [ S2 ].", "Applied [S2]."),
        ("Both [S1, S3].", "Both [S1][S3]."),
        ("Wide \u3010S4\u3011.", "Wide [S4]."),
        ("A [list] and [NAME_1] stay.", "A [list] and [NAME_1] stay."),
    ],
)
def test_citations_are_written_one_way(written: str, shown: str) -> None:
    assert agent.tidy(written) == shown
