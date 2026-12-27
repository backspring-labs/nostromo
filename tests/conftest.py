import pytest


@pytest.fixture(autouse=True)
def spending_is_known(monkeypatch, request):
    """The month's spending as the spend record holds it: read just now, and nothing spent. The tests' clocks
    stand still in the past, where no record of today's is current. test_campaign_share.py uses real records."""
    if request.module.__name__ != "test_campaign_share":
        monkeypatch.setattr("runtime.campaigns.share.spent", lambda role, now, reviews: {"current": True, "usd": 0.0, "reviews": set()})
