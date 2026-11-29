"""Agents: work with several steps that pauses for the owner (D-064)."""

import os

# The agent library can report runs to an outside service. It never may: the runs hold the
# owner's own words (golden rule 4).
os.environ["LANGSMITH_TRACING"] = "false"
os.environ["LANGCHAIN_TRACING_V2"] = "false"
