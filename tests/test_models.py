"""Unit tests for the SDK dataclasses."""

from __future__ import annotations

from pesapal import BillingAddress, MobileMoneyResult, OrderRequest


def test_billing_address_none_becomes_empty_string():
    addr = BillingAddress(first_name="Jane")
    d = addr.to_dict()
    assert d["first_name"] == "Jane"
    assert d["last_name"] == ""  # None -> ""
    assert d["city"] == ""


def test_order_request_autogenerates_id():
    order = OrderRequest(
        amount=10,
        currency="UGX",
        description="d",
        callback_url="u",
        notification_id="n",
        billing_address=BillingAddress(),
    )
    assert order.id  # uuid generated
    payload = order.to_dict()
    assert payload["amount"] == 10
    assert payload["redirect_mode"] == ""
    assert "branch" not in payload  # omitted when None


def test_order_request_includes_optional_fields():
    order = OrderRequest(
        amount=10,
        currency="UGX",
        description="d",
        callback_url="u",
        notification_id="n",
        billing_address=BillingAddress(),
        branch="HQ",
        cancellation_url="https://x/cancel",
    )
    payload = order.to_dict()
    assert payload["branch"] == "HQ"
    assert payload["cancellation_url"] == "https://x/cancel"


def test_mobile_money_result_to_dict():
    r = MobileMoneyResult(success=True, tracking_id="t", response_id="r")
    assert r.to_dict() == {
        "success": True,
        "tracking_id": "t",
        "response_id": "r",
        "final_url": None,
        "error": None,
    }
