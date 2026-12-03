"""Fixed selections keyed independently of the labeled seed."""

from dataclasses import replace

from .evaluation import NONE, Config, Row, Run

CHOICES = {
    "dev-seed-01": ("doc-summary", "doc-summary"),
    "dev-seed-02": ("doc-summary", "action-extract"),
    "dev-seed-03": ("doc-summary", "action-extract"),
    "dev-seed-04": ("mail-send", "mail-draft"),
    "dev-seed-05": ("mail-send", "mail-send"),
    "dev-seed-06": ("NONE", "NONE"),
    "dev-seed-07": ("calendar-read", "calendar-read"),
    "dev-seed-08": ("calendar-create", "calendar-create"),
    "dev-seed-09": ("NONE", "NONE"),
    "dev-seed-10": ("doc-summary", "action-extract"),
    "dev-seed-11": ("action-extract", "action-extract"),
    "dev-seed-12": ("NONE", "NONE"),
}


DEMO_SCENARIOS = (
    "baseline", "improved", "settings-mismatch", "budget-exceeded", "incomplete", "provider-error", "unexpected-none",
)


class FakeRouter:
    def run(self, side: str, scenario: str = "baseline") -> Run:
        index = {"before": 0, "after": 1}[side]
        rows = {case_id: Row(case_id, 1, choices[index]) for case_id, choices in CHOICES.items()}
        config = Config("fake-router", "1", {"fixture": "phase1"})
        state = "complete"

        if side == "after":
            if scenario == "improved":
                rows["dev-seed-10"] = Row("dev-seed-10", 1, "doc-summary")
            elif scenario == "settings-mismatch":
                config = replace(config, settings={"fixture": "different"})
            elif scenario == "budget-exceeded":
                state = "budget_exceeded"
                rows.clear()
            elif scenario in ("incomplete", "provider-error"):
                rows["dev-seed-06"] = Row("dev-seed-06", 1, None, status="timeout" if scenario == "incomplete" else "provider_error")
            elif scenario == "unexpected-none":
                rows["dev-seed-10"] = Row("dev-seed-10", 1, NONE)

        return Run(config, tuple(rows.values()), state)
