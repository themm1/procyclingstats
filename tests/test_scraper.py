from types import SimpleNamespace

import pytest

from procyclingstats import Scraper
from procyclingstats import scraper as scraper_module


@pytest.mark.parametrize(
    ("has_cloudscraper", "message"),
    [
        (True, "cloudscraper is installed but the request is still blocked"),
        (False, "Install the optional 'cloudscraper' dependency"),
    ],
)
def test_blocked_request_error_guidance(
        monkeypatch, has_cloudscraper, message) -> None:
    class BlockedSession:
        def get(self, url, timeout):
            return SimpleNamespace(status_code=403, text="Forbidden")

    monkeypatch.setattr(scraper_module, "HAS_CLOUDSCRAPER", has_cloudscraper)
    monkeypatch.setattr(
        Scraper,
        "_get_session",
        classmethod(lambda cls: BlockedSession()),
    )
    monkeypatch.setattr(scraper_module.time, "sleep", lambda delay: None)
    scraper = Scraper("rider/example", update_html=False)

    with pytest.raises(ConnectionError, match=message):
        scraper._make_request(scraper.url)
