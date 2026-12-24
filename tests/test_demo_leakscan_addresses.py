"""Private addresses must be found wherever they sit in a sentence.

Planted addresses are built by concatenation so this file never contains one.
"""

import pytest

from scripts.demo import leakscan


def _categories(text):
    return [f.category for f in leakscan.scan_text(text, {})]


@pytest.mark.parametrize(
    "text",
    [
        "connect to 10." + "1.2.3.",
        "the NAS is 192.168" + ".1.20. Then mount it",
        "see 172.20" + ".0.9...",
        "shared range 100.101" + ".2.3.",
        "host..10." + "1.2.3",
        "link FE80" + "::1FF:FE23:4567",
        "ula FD12" + ":3456:789A::1",
    ],
)
def test_private_address_next_to_punctuation_or_in_capitals(text):
    assert _categories(text) == ["private IP"]


def test_longer_dotted_numbers_are_still_not_addresses():
    assert _categories("ends a sentence: 10." + "1.2.3.") == ["private IP"]
    assert _categories("build 10." + "1.2.3.4 of 2.10." + "1.2.3 and 110." + "1.2.3.") == []
    assert _categories("public 203.0.113.7. loopback 127.0.0.1.") == []
