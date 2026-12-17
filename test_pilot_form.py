"""The survey builder (pilot_form.gs) must ask exactly what PILOT_TEST.md says."""

import re
from pathlib import Path

ROOT = Path(__file__).parent
SCRIPT = (ROOT / "pilot_form.gs").read_text(encoding="utf-8")
PLAN = (ROOT / "PILOT_TEST.md").read_text(encoding="utf-8")


def _script_list(name: str) -> list[str]:
    body = re.search(rf"const {name} = \[(.*?)\];", SCRIPT, re.S).group(1)
    return re.findall(r'"([^"]+)"', body)


def test_survey_questions_match_the_pilot_plan():
    section = PLAN.split("## แบบประเมินหลังใช้", 1)[1].split("\n## ", 1)[0]
    assert _script_list("RATINGS") == re.findall(r"^\d\. (.+)$", section, re.M)
    assert _script_list("OPEN_QUESTIONS") == re.findall(r"^- (.+)$", section.split("คำถามปลายเปิด:", 1)[1], re.M)


def test_survey_is_anonymous_and_separates_students_from_teachers():
    assert _script_list("ROLES")[:2] == ["นักเรียน", "ครู"]
    assert ".setCollectEmail(false)" in SCRIPT
    assert ".setPublishingSummary(false)" in SCRIPT
