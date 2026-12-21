"""Rules that read Item 4.01 and going-concern texts."""

from src.labels.texts import auditor_change, going_concern

ITEM = "Item 4.01 Changes in Registrant's Certifying Accountant. "
REPORT = "Report of Independent Registered Public Accounting Firm. We have audited the company. "
DOUBT = "substantial doubt about its ability to continue as a going concern."


def test_resignation():
    assert auditor_change(ITEM + "On March 3, ABC LLP resigned as auditor.")[0] == "resignation"


def test_dismissal():
    assert auditor_change(ITEM + "The audit committee dismissed ABC LLP.")[0] == "dismissal"


def test_firm_merger_outranks_resignation():
    text = ITEM + "ABC LLP resigned because its practice was combined with XYZ LLP."
    assert auditor_change(text)[0] == "firm_merger"


def test_going_concern_in_report():
    assert going_concern(REPORT + "These factors raise " + DOUBT)[0] == "going_concern"


def test_doubt_alleviated_does_not_count():
    text = REPORT + "Management's plans alleviate the " + DOUBT
    assert going_concern(text)[0] == "no_report_doubt"


def test_doubt_outside_report():
    assert going_concern("Risk factors. Conditions raise " + DOUBT)[0] == "no_report"
