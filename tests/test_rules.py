"""Boundary cases for the rule engine (the gold-label source)."""
import pytest

from magiali.rules import days_left, decide

V, E, N, M = "BUSINESS_VIOLATED", "ENTITLED", "NOT_ENTITLED", "MISSING_INFO"


def dist(**kw):
    f = dict(days_since_receipt=10, price=1000, product_exception="none", protected_consumer=False,
             had_phone_conversation=False, business_response="not_asked_yet", fee_amount=None, refund_days_waited=None)
    f.update(kw)
    return decide("DISTANCE_CANCEL", f).verdict


@pytest.mark.parametrize("days,exp", [(13, E), (14, E), (15, N), (None, M)])
def test_distance_14_days(days, exp):
    assert dist(days_since_receipt=days) == exp


def test_distance_senior_phone_4_months():
    assert dist(days_since_receipt=60, protected_consumer=True, had_phone_conversation=True) == E
    assert dist(days_since_receipt=60, protected_consumer=True, had_phone_conversation=False) == N
    assert dist(days_since_receipt=60, protected_consumer=True, had_phone_conversation=None) == M
    assert dist(days_since_receipt=121, protected_consumer=True, had_phone_conversation=True) == N
    # 14ג1(ג): the 4 months run from the later of receipt and the details document
    assert dist(days_since_receipt=130, days_since_details_doc=20, protected_consumer=True, had_phone_conversation=True) == E
    assert dist(days_since_receipt=130, days_since_details_doc=125, protected_consumer=True, had_phone_conversation=True) == N
    assert days_left("DISTANCE_CANCEL", dict(days_since_receipt=130, days_since_details_doc=20, protected_consumer=True, had_phone_conversation=True)) == 100


@pytest.mark.parametrize("price,fee,exp", [(1000, 50, E), (1000, 51, V), (4000, 100, E), (4000, 150, V), (None, 30, M), (None, 120, V)])
def test_distance_fee_cap(price, fee, exp):
    assert dist(price=price, business_response="charged_fee", fee_amount=fee) == exp


def test_distance_exception_and_refusal():
    assert dist(product_exception="custom_made", business_response="refused") == N
    # store-only exceptions (reg. 6) do not apply to distance sales (14ג(ד))
    assert dist(product_exception="swimwear_underwear") == E
    assert dist(business_response="refused") == V
    assert dist(business_response="voucher_only") == V
    assert dist(business_response="refund_delayed", refund_days_waited=15) == V
    assert dist(business_response="refund_delayed", refund_days_waited=14) == E


def store(**kw):
    f = dict(product_category="clothing_footwear", days_since_purchase=1, price=200, used_or_damaged=False,
             has_tag=True, product_exception="none", business_response="not_asked_yet", fee_amount=None)
    f.update(kw)
    return decide("STORE_CANCEL", f).verdict


def test_store_clothing():
    assert store(days_since_purchase=2) == E
    assert store(days_since_purchase=3) == N
    assert store(has_tag=False) == N
    assert store(has_tag=None) == M
    assert store(price=45) == N
    assert store(price=None) == M
    assert store(product_exception="swimwear_underwear") == N


def test_store_furniture_and_other():
    assert store(product_category="furniture_electric_home", days_since_purchase=14, has_tag=None) == E
    assert store(product_category="furniture_electric_home", days_since_purchase=15, has_tag=None) == N
    assert store(product_category="other", packaging_unopened=False) == N
    assert store(product_category="other", packaging_unopened=True, days_since_purchase=10) == E
    assert store(product_category="other", packaging_unopened=None) == M
    assert store(business_response="refused") == V


def test_technician_18a():
    t = lambda d, late=False: decide("TECHNICIAN_LATE", dict(delay_minutes=d, cancelled_late_by_business=late, business_response="not_asked_yet"))
    assert t(90).verdict == N
    assert t(120).verdict == N
    assert t(130).verdict == V and "אין פיצוי קבוע" in t(130).remedy
    assert t(240).verdict == V and "300" not in t(240).remedy
    assert t(245).verdict == V and "300" in t(245).remedy
    assert t(305).verdict == V and "600" in t(305).remedy
    assert t(None).verdict == M
    assert t(30, late=True).verdict == V


def test_shelf_register():
    s = lambda a, b, r="not_asked_yet": decide("SHELF_VS_REGISTER", dict(shelf_price=a, register_price=b, business_response=r)).verdict
    assert s(20.9, 28.9) == V  # already charged above the binding price
    assert s(20.9, 28.9, "refused") == V
    assert s(20.9, 20.9) == N
    assert s(None, 28.9) == M


def test_card_voucher_price():
    assert decide("CARD_MINIMUM", dict(accepts_cards=True)).verdict == V
    assert decide("CARD_MINIMUM", dict(accepts_cards=False)).verdict == N
    assert decide("CREDIT_VOUCHER", dict(validity_months=12)).verdict == V
    assert decide("CREDIT_VOUCHER", dict(validity_months=24, sale_restriction=False)).verdict == E
    assert decide("CREDIT_VOUCHER", dict(validity_months=24, sale_restriction=False, wants_cash_instead=True)).verdict == N
    assert decide("PRICE_DISPLAY", dict(foreign_currency_only=True)).verdict == V
    assert decide("PRICE_DISPLAY", dict(foreign_currency_only=True, sector_exception=True)).verdict == N


def test_subscription_and_term():
    s = lambda **kw: decide("SUBSCRIPTION_CANCEL", kw).verdict
    assert s(cancel_channel="email", business_demands_channel=True) == V
    assert s(cancel_channel="email", charged_after_request=True, days_since_request=4) == V
    assert s(cancel_channel="registered_mail", charged_after_request=True, days_since_request=5) == N
    assert s(cancel_channel="email", charged_after_request=True) == M
    t = lambda **kw: decide("FIXED_TERM_RENEWAL", kw).verdict
    assert t(sector="other", auto_renewed=True, price_after_stated_in_advance=False, notice_given=True) == V
    assert t(sector="cellular", auto_renewed=True, notice_given=True) == N
    assert t(sector="cellular", auto_renewed=True, notice_given=False) == V
    assert t(sector="other", auto_renewed=True) == M


def test_sign():
    f = dict(product_category="furniture_electric_home", days_since_purchase=5, price=3000, used_or_damaged=False,
             sign_mentions_legal_exceptions=True, business_response="refused")
    assert decide("NO_RETURNS_SIGN", f).verdict == V
    assert decide("NO_RETURNS_SIGN", dict(f, business_response="not_asked_yet")).verdict == E
    assert decide("NO_RETURNS_SIGN", dict(f, business_response="not_asked_yet", days_since_purchase=20)).verdict == N
    # an unqualified "no returns" sign is itself a violation (2(ב2))
    assert decide("NO_RETURNS_SIGN", dict(f, sign_mentions_legal_exceptions=False, days_since_purchase=20)).verdict == V


def test_refer():
    assert decide("REF_WARRANTY", {}).verdict == "REFER"


# ---- rules added to cover every week-5 rule
def test_distance_details_document_later():
    assert dist(days_since_receipt=20, days_since_details_doc=10) == E
    assert decide("DISTANCE_CANCEL", dict(days_since_receipt=20, days_since_details_doc=10, product_exception="none")).rule_id == "DIST-DOC"
    assert dist(days_since_receipt=20, days_since_details_doc=15) == N
    assert dist(days_since_receipt=20, days_since_details_doc=None) == N


def test_store_jewelry_refund_fee():
    j = dict(product_category="jewelry", has_tag=None)
    assert store(**j, price=2900, days_since_purchase=2) == E
    assert store(**j, price=2900, days_since_purchase=3) == N
    assert store(**j, price=3100, days_since_purchase=1) == N
    assert store(**j, price=None) == M
    assert store(business_response="refund_delayed", refund_days_waited=7) == E
    assert store(business_response="refund_delayed", refund_days_waited=8) == V
    d = decide("STORE_CANCEL", dict(product_category="furniture_electric_home", days_since_purchase=3, price=3000,
                                    used_or_damaged=False, product_exception="none", business_response="charged_fee", fee_amount=150))
    assert d.verdict == V and d.rule_id == "STORE-FEE"


def test_voucher_change_and_face():
    v = lambda **kw: decide("CREDIT_VOUCHER", dict(validity_months=24, sale_restriction=False, **kw))
    assert v(change_refused=True, voucher_value=500, balance_left=25).verdict == V
    assert v(change_refused=True, voucher_value=500, balance_left=26).verdict == N
    assert v(change_refused=True, voucher_value=4000, balance_left=100).verdict == V
    assert v(change_refused=True, voucher_value=None, balance_left=20).verdict == M
    assert v(face_value_below_paid=True).verdict == V
    assert v(requires_invoice=True).verdict == V


def test_term_extension_and_technician_hours():
    t = lambda **kw: decide("FIXED_TERM_RENEWAL", dict(sector="other", **kw)).verdict
    assert t(extension_agreed_late=True, price_raised_first_30_days=True) == V
    assert t(extension_agreed_late=True, price_raised_first_30_days=False) == N
    assert t(extension_agreed_late=True) == M
    assert decide("TECHNICIAN_LATE", dict(delay_minutes=10, visit_outside_legal_hours=True)).verdict == V


def test_referrals_have_contact():
    from magiali.schema import REFER_CLASSES
    for c in list(REFER_CLASSES) + ["OUT_OF_DOMAIN"]:
        d = decide(c, {})
        assert d.verdict == "REFER" and ("לפנות" in d.remedy or "מחוץ" in d.remedy)


def test_delivery_delay():
    d = lambda **kw: decide("DELIVERY_DELAY", kw).verdict
    assert d(delivery_kind="late_date", days_late=0) == N
    assert d(delivery_kind="late_date", days_late=3) == E
    assert d(delivery_kind="late_date", days_late=3, business_response="charged_fee") == V
    assert d(delivery_kind="late_date", days_late=3, business_response="refused") == V
    assert d(delivery_kind="late_date", days_late=3, business_response="refund_delayed", refund_days_waited=15) == V
    assert d(delivery_kind="late_date") == M
    assert d(delivery_kind="timed_slot", wait_minutes=120) == N
    assert d(delivery_kind="timed_slot", wait_minutes=130) == V
    assert "600" in decide("DELIVERY_DELAY", dict(delivery_kind="timed_slot", wait_minutes=310)).remedy
    assert d(delivery_kind="timed_slot") == M
