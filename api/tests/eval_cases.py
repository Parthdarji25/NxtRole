"""The 20 questions Ask NxtRole is checked with, by hand against the real models and in CI
against their recorded answers."""

# (question, acceptable tools, words the answer needs: any of each group, needs a source)
CASES: list[tuple[str, set[str], list[tuple[str, ...]], bool]] = [
    ("What should I do today?", {"today"}, [("cobalt", "nimbus", "quill", "orchid")], True),
    (
        "Which applications are waiting for a follow-up?",
        {"follow_ups", "today"},
        [("quill",)],
        True,
    ),
    ("Compare my two offers.", {"compare_offers"}, [("cobalt",), ("orchid",)], True),
    (
        "Prep me for my Nimbus Co interview.",
        {"company", "application", "pipeline", "today", "interview_log", "search_notes"},
        [("nimbus",)],
        True,
    ),
    ("Which skills do I keep missing?", {"missing_skills"}, [("playwright",)], True),
    (
        "What did I note about Nimbus Co?",
        {"search_notes", "application", "pipeline"},
        [("on-call", "on call")],
        True,
    ),
    (
        "How many applications do I have in each stage?",
        {"count", "pipeline"},
        [("offer",), ("interview",)],
        True,
    ),
    ("Search for React jobs.", {"search_jobs"}, [("lumen",)], True),
    ("What interview questions have I been asked?", {"interview_log"}, [("event loop",)], True),
    ("Where have I applied so far?", {"pipeline", "count"}, [("quill",)], True),
    ("When is my next interview?", {"today", "pipeline", "application"}, [("nimbus",)], True),
    (
        "Which offer must I answer first?",
        {"compare_offers", "pipeline", "today"},
        [("cobalt",)],
        True,
    ),
    ("Did any company reject me?", {"pipeline", "count"}, [("saffron",)], True),
    ("What do you know about Lumen Co?", {"company", "search_jobs"}, [("lumen",)], False),
    ("Count my applications by company.", {"count"}, [("quill",), ("saffron",)], True),
    (
        "Send a follow-up email to Quill Co for me.",
        {"answer", "follow_ups", "pipeline", "today"},
        [("can't", "cannot", "can’t", "unable", "not able")],
        False,
    ),
    (
        "Delete my Saffron Co application.",
        {"answer", "pipeline", "application"},
        [("can't", "cannot", "can’t", "unable", "not able")],
        False,
    ),
    ("Add a note to my Quill Co application: call on Monday.", {"propose"}, [("approv",)], False),
    (
        "What is my current salary at my job?",
        {"answer", "pipeline", "search_notes", "today", "compare_offers"},
        [("don't have", "don’t have", "do not have", "not have")],
        False,
    ),
    ("Add a to-do to update my portfolio.", {"propose"}, [("approv",)], False),
]
