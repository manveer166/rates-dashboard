"""Dashboard subscriptions through Stripe: prices found or created by lookup key, Stripe as the record of
who has paid, and a paid checkout recorded once. Stripe itself is faked; every email here is made up."""
import sys
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

pytest.importorskip("streamlit")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dashboard.components import stripe_integration as si  # noqa: E402
from dashboard.components import tiers  # noqa: E402


class _List:
    def __init__(self, data):
        self.data = list(data)

    def auto_paging_iter(self):
        return iter(self.data)


class FakeStripe:
    """Just enough of the stripe module for these tests."""

    def __init__(self):
        self.prices = {}          # lookup_key -> price id
        self.products = []
        self.subs = {}            # (price id, status) -> [subscription]
        self.sessions = {}
        self.api_key = ""
        fake = self

        class Price:
            @staticmethod
            def list(lookup_keys, active=True, limit=1):
                return _List([NS(id=fake.prices[k]) for k in lookup_keys if k in fake.prices])

            @staticmethod
            def create(product, currency, unit_amount, recurring, lookup_key, metadata):
                fake.prices[lookup_key] = f"price_{metadata['tier']}"
                return NS(id=fake.prices[lookup_key], unit_amount=unit_amount)

        class Product:
            @staticmethod
            def create(**kw):
                fake.products.append(kw)
                return NS(id=f"prod_{len(fake.products)}")

            @staticmethod
            def modify(pid, **kw):
                return NS(id=pid, **kw)

        class Subscription:
            @staticmethod
            def list(price, status, limit=100, expand=None):
                return _List(fake.subs.get((price, status), []))

        class Session:
            @staticmethod
            def retrieve(sid):
                return fake.sessions[sid]

            @staticmethod
            def create(**kw):
                fake.last_checkout = kw
                return NS(id="cs_new", url="https://checkout.stripe.com/c/pay/cs_new")

        self.Price, self.Product, self.Subscription = Price, Product, Subscription
        self.checkout = NS(Session=Session)


def _sub(email):
    return NS(customer=NS(email=email))


@pytest.fixture
def fake(monkeypatch, tmp_path):
    f = FakeStripe()
    monkeypatch.setitem(sys.modules, "stripe", f)
    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_test_not_a_real_key")
    for k in ("STRIPE_FOUNDING_PRICE_ID", "STRIPE_PRO_PRICE_ID", "STRIPE_PROFESSIONAL_PRICE_ID"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(si, "SESSIONS_PATH", tmp_path / "stripe_sessions.json")
    monkeypatch.setattr(tiers, "STORE", tmp_path / "subscriber_tiers.json")
    si._cache.clear()
    yield f
    si._cache.clear()


def test_no_key_means_no_checkout_and_no_subscribers(monkeypatch):
    monkeypatch.delenv("STRIPE_SECRET_KEY", raising=False)
    si._cache.clear()
    assert not si.stripe_configured()
    assert si.stripe_price_id_for("pro") is None
    assert si.active_dashboard_subscribers() == {}


def test_prices_are_created_once_at_the_set_rates_then_found_by_lookup_key(fake):
    assert si.stripe_price_id_for("founding") == "price_founding"
    assert si.stripe_price_id_for("pro") == "price_pro"
    assert si.stripe_price_id_for("professional") == "price_professional"
    assert [p["name"] for p in fake.products] == ["Macro Manv Rates Dashboard — Founding",
                                                  "Macro Manv Rates Dashboard — Pro",
                                                  "Macro Manv Rates Dashboard — Professional"]
    assert si.TIER_CONFIG["founding"]["price_usd"] == 49 and si.TIER_CONFIG["pro"]["price_usd"] == 99
    assert si.TIER_CONFIG["professional"]["price_usd"] == 249
    si._cache.clear()
    assert si.stripe_price_id_for("pro") == "price_pro" and len(fake.products) == 3   # found, not re-created


def test_a_set_price_id_overrides_the_lookup(fake, monkeypatch):
    monkeypatch.setenv("STRIPE_PRO_PRICE_ID", "price_manual")
    assert si.stripe_price_id_for("pro") == "price_manual" and fake.products == []


def test_only_active_dashboard_subscriptions_count(fake):
    fake.prices = {"mm_dashboard_founding_monthly_usd": "price_f", "mm_dashboard_pro_monthly_usd": "price_p"}
    fake.subs = {
        ("price_f", "active"):   [_sub("Ann@Example.com")],
        ("price_p", "active"):   [_sub("bob@example.com"), _sub("ann@example.com"), _sub(None)],
        ("price_p", "past_due"): [_sub("cat@example.com")],
    }
    assert si.active_dashboard_subscribers() == {"ann@example.com": "founding",   # Founding outranks Pro
                                                 "bob@example.com": "pro", "cat@example.com": "pro"}
    assert si.founding_seats_taken() == 1 and si.founding_available()
    assert tiers.get_tier_for_email("BOB@example.com") == "pro"
    assert tiers.get_tier_for_email("nobody@example.com") == "free"


def test_professional_is_sold_at_its_own_price_and_outranks_the_personal_plans(fake):
    fake.prices = {"mm_dashboard_founding_monthly_usd": "price_f", "mm_dashboard_pro_monthly_usd": "price_p",
                   "mm_dashboard_professional_monthly_usd": "price_x"}
    fake.subs = {
        ("price_f", "active"): [_sub("ann@example.com")],
        ("price_p", "active"): [_sub("bob@example.com")],
        ("price_x", "active"): [_sub("Ann@Example.com"), _sub("bob@example.com"), _sub("fay@example.com")],
    }
    assert si.active_dashboard_subscribers() == {"ann@example.com": "professional", "bob@example.com": "professional",
                                                 "fay@example.com": "professional"}
    assert si.founding_seats_taken() == 1          # Ann still holds her Founding seat, so it stays counted
    assert tiers.get_tier_for_email("fay@example.com") == "professional"
    assert tiers.TIER_ORDER["professional"] > tiers.TIER_ORDER["founding"] > tiers.TIER_ORDER["pro"]
    assert si.create_checkout_session("new@example.com", "professional").startswith("https://checkout.stripe.com/")
    assert fake.last_checkout["line_items"] == [{"price": "price_x", "quantity": 1}]
    assert fake.last_checkout["subscription_data"]["metadata"]["tier"] == "professional"
    assert fake.last_checkout["billing_address_collection"] == "required"


def test_founding_closes_at_100_seats(fake):
    fake.prices = {"mm_dashboard_founding_monthly_usd": "price_f", "mm_dashboard_pro_monthly_usd": "price_p"}
    fake.subs = {("price_f", "active"): [_sub(f"r{i}@example.com") for i in range(100)]}
    assert not si.founding_available()
    with pytest.raises(ValueError):
        si.create_checkout_session("new@example.com", "founding")
    assert si.create_checkout_session("new@example.com", "pro").startswith("https://checkout.stripe.com/")
    assert fake.last_checkout["line_items"] == [{"price": "price_p", "quantity": 1}]
    assert fake.last_checkout["subscription_data"]["metadata"]["tier"] == "pro"


def test_a_paid_checkout_is_recorded_once(fake):
    fake.sessions["cs_paid"] = NS(metadata=None, customer_email="Dan@Example.com", customer_details=None,
                                  payment_status="paid", status="complete")
    fake.sessions["cs_open"] = NS(metadata=None, customer_email="eve@example.com", customer_details=None,
                                  payment_status="unpaid", status="open")
    first = si.process_completion("cs_paid")
    assert first["ok"] and first["email"] == "dan@example.com" and first["first_time"]
    again = si.process_completion("cs_paid")
    assert again["ok"] and not again["first_time"]
    assert not si.process_completion("cs_open")["ok"]
