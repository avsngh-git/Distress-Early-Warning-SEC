import pytest

from src.eda.item204 import classify

TITLE = (
    "Item 2.04 Triggering Events That Accelerate or Increase a Direct Financial Obligation "
    "or an Obligation under an Off-Balance Sheet Arrangement. "
)
PAD = "The notes were issued under an indenture with the trustee. " * 12


@pytest.mark.parametrize(
    ("body", "items", "expected"),
    [
        ("The Company received a Notice of Default from its lender. ", "2.04", "default"),
        ("The Company is in default under the debentures. ", "2.04", "default"),
        ("The Company was unable to make the required payment. ", "2.04", "default"),
        ("The Company elected to redeem all outstanding notes. ", "2.04,9.01", "routine"),
        ("The credit agreement contains customary events of default and refinances the prior "
         "loan. ", "1.01,2.04", "routine"),
        ("An event of default currently exists, so the holder may require the Company to redeem "
         "the note at the redemption price. ", "2.04", "default"),
        ("No event of default has occurred. The notes will be redeemed. ", "2.04", "routine"),
        ("The Chapter 11 filing constituted an event of default. ", "1.03,2.04", "bankruptcy"),
        ("The tax court issued its judgment. ", "2.04", "unclear"),
    ],
)
def test_classify(body, items, expected):
    assert classify(TITLE + body + PAD, items) == expected


def test_short_section_follows_its_cross_reference():
    text = (
        "Item 1.01 Entry. The Company and its lender signed a forbearance agreement. " + PAD
        + TITLE + "See Item 1.01 above. Item 9.01 Exhibits."
    )
    assert classify(text, "1.01,2.04") == "default"


def test_filing_without_item_headings_uses_the_whole_text():
    assert classify("The Company received a notice of default. " + PAD, "2.04") == "default"
