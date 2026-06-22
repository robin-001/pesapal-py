"""Unit tests for :class:`pesapal.PesapalClient` using mocked HTTP."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
import responses

from pesapal import (
    BillingAddress,
    OrderRequest,
    PesapalAPIError,
    PesapalAuthError,
    PesapalClient,
    PesapalConfigError,
)
from pesapal.client import SANDBOX_BASE_URL

BASE = SANDBOX_BASE_URL


def make_client():
    return PesapalClient("ck", "cs", sandbox=True)


def _future_iso(seconds: int = 3600) -> str:
    return (
        datetime.now(timezone.utc) + timedelta(seconds=seconds)
    ).replace(tzinfo=None).isoformat()


def register_auth(token: str = "tok-123", expiry_seconds: int = 3600):
    responses.add(
        responses.POST,
        f"{BASE}/api/Auth/RequestToken",
        json={"token": token, "expiryDate": _future_iso(expiry_seconds)},
        status=200,
    )


# ----------------------------------------------------------------------
# Configuration / auth
# ----------------------------------------------------------------------
def test_missing_credentials_raises():
    with pytest.raises(PesapalConfigError):
        PesapalClient("", "")


def test_base_url_selection():
    assert make_client().base_url == SANDBOX_BASE_URL
    prod = PesapalClient("k", "s")
    assert prod.base_url == "https://pay.pesapal.com/v3"
    custom = PesapalClient("k", "s", base_url="https://x.example/v3/")
    assert custom.base_url == "https://x.example/v3"


def test_from_env_reads_credentials(monkeypatch):
    monkeypatch.setenv("PESAPAL_CONSUMER_KEY", "env-key")
    monkeypatch.setenv("PESAPAL_CONSUMER_SECRET", "env-secret")
    monkeypatch.setenv("PESAPAL_SANDBOX_BASE_URL", "https://sandbox.example/v3")
    monkeypatch.setenv("PESAPAL_PRODUCTION_BASE_URL", "https://prod.example/v3")

    client = PesapalClient.from_env(sandbox=True, load_dotenv=False)
    assert client.consumer_key == "env-key"
    assert client.consumer_secret == "env-secret"
    assert client.base_url == "https://sandbox.example/v3"

    prod = PesapalClient.from_env(sandbox=False, load_dotenv=False)
    assert prod.base_url == "https://prod.example/v3"


def test_from_env_falls_back_to_defaults(monkeypatch):
    monkeypatch.setenv("PESAPAL_CONSUMER_KEY", "k")
    monkeypatch.setenv("PESAPAL_CONSUMER_SECRET", "s")
    monkeypatch.delenv("PESAPAL_SANDBOX_BASE_URL", raising=False)
    monkeypatch.delenv("PESAPAL_PRODUCTION_BASE_URL", raising=False)

    client = PesapalClient.from_env(sandbox=True, load_dotenv=False)
    assert client.base_url == SANDBOX_BASE_URL


def test_from_env_missing_credentials_raises(monkeypatch):
    monkeypatch.delenv("PESAPAL_CONSUMER_KEY", raising=False)
    monkeypatch.delenv("PESAPAL_CONSUMER_SECRET", raising=False)
    with pytest.raises(PesapalConfigError):
        PesapalClient.from_env(load_dotenv=False)


@responses.activate
def test_authenticate_caches_token():
    register_auth("abc")
    client = make_client()
    assert client.authenticate() == "abc"
    assert client.token == "abc"


@responses.activate
def test_authenticate_no_token_raises():
    responses.add(
        responses.POST,
        f"{BASE}/api/Auth/RequestToken",
        json={"error": "bad creds"},
        status=200,
    )
    with pytest.raises(PesapalAuthError):
        make_client().authenticate()


@responses.activate
def test_token_refreshed_when_expired():
    # First token already expired -> a protected call should re-auth.
    responses.add(
        responses.POST,
        f"{BASE}/api/Auth/RequestToken",
        json={"token": "expired", "expiryDate": _future_iso(-10)},
        status=200,
    )
    responses.add(
        responses.POST,
        f"{BASE}/api/Auth/RequestToken",
        json={"token": "fresh", "expiryDate": _future_iso(3600)},
        status=200,
    )
    responses.add(
        responses.GET,
        f"{BASE}/api/URLSetup/GetIpnList",
        json=[],
        status=200,
    )
    client = make_client()
    client.authenticate()  # caches the expired token
    client.get_ipn_list()  # should trigger a refresh
    auth_calls = [
        c for c in responses.calls if c.request.url.endswith("RequestToken")
    ]
    assert len(auth_calls) == 2
    assert client.token == "fresh"


# ----------------------------------------------------------------------
# Orders / transactions
# ----------------------------------------------------------------------
@responses.activate
def test_submit_order_sends_bearer_and_payload():
    register_auth()
    responses.add(
        responses.POST,
        f"{BASE}/api/Transactions/SubmitOrderRequest",
        json={
            "order_tracking_id": "ot-1",
            "merchant_reference": "mr-1",
            "redirect_url": "https://pay.pesapal.com/iframe/...",
            "error": None,
            "status": "200",
        },
        status=200,
    )
    client = make_client()
    order = OrderRequest(
        amount=1000,
        currency="UGX",
        description="Test",
        callback_url="https://cb.example",
        notification_id="ipn-1",
        billing_address=BillingAddress(first_name="Jane", last_name="Doe"),
    )
    result = client.submit_order(order)
    assert result["order_tracking_id"] == "ot-1"

    submit_call = responses.calls[-1].request
    assert submit_call.headers["Authorization"] == "Bearer tok-123"
    import json as _json

    body = _json.loads(submit_call.body)
    assert body["amount"] == 1000
    assert body["notification_id"] == "ipn-1"
    assert body["billing_address"]["first_name"] == "Jane"


@responses.activate
def test_submit_order_accepts_dict():
    register_auth()
    responses.add(
        responses.POST,
        f"{BASE}/api/Transactions/SubmitOrderRequest",
        json={"order_tracking_id": "ot-2", "error": None, "status": "200"},
        status=200,
    )
    client = make_client()
    result = client.submit_order({"amount": 5, "currency": "UGX"})
    assert result["order_tracking_id"] == "ot-2"


@responses.activate
def test_get_transaction_status_passes_query():
    register_auth()
    responses.add(
        responses.GET,
        f"{BASE}/api/Transactions/GetTransactionStatus",
        json={"payment_status_description": "Completed", "error": None},
        status=200,
    )
    client = make_client()
    status = client.get_transaction_status("ot-9")
    assert status["payment_status_description"] == "Completed"
    assert "orderTrackingId=ot-9" in responses.calls[-1].request.url


@responses.activate
def test_refund_request():
    register_auth()
    responses.add(
        responses.POST,
        f"{BASE}/api/Transactions/RefundRequest",
        json={"status": "200", "message": "Refund request successfully"},
        status=200,
    )
    client = make_client()
    out = client.refund("conf-1", 1000, "Operator", "reason")
    assert out["message"] == "Refund request successfully"
    import json as _json

    body = _json.loads(responses.calls[-1].request.body)
    assert body["amount"] == "1000"  # coerced to string


@responses.activate
def test_cancel_order():
    register_auth()
    responses.add(
        responses.POST,
        f"{BASE}/api/Transactions/CancelOrder",
        json={"status": "200", "message": "ok"},
        status=200,
    )
    client = make_client()
    out = client.cancel_order("ot-3")
    assert out["status"] == "200"


@responses.activate
def test_register_ipn():
    register_auth()
    responses.add(
        responses.POST,
        f"{BASE}/api/URLSetup/RegisterIPN",
        json={"ipn_id": "ipn-xyz", "status": "200"},
        status=200,
    )
    client = make_client()
    out = client.register_ipn("https://cb.example/ipn", "POST")
    assert out["ipn_id"] == "ipn-xyz"


# ----------------------------------------------------------------------
# Error handling
# ----------------------------------------------------------------------
@responses.activate
def test_api_error_from_error_object():
    register_auth()
    responses.add(
        responses.GET,
        f"{BASE}/api/Transactions/GetTransactionStatus",
        json={
            "error": {
                "error_type": "api_error",
                "code": "404",
                "message": "Order not found",
            },
            "status": "404",
        },
        status=200,
    )
    client = make_client()
    with pytest.raises(PesapalAPIError) as exc:
        client.get_transaction_status("missing")
    assert "Order not found" in str(exc.value)
    assert exc.value.error["code"] == "404"


@responses.activate
def test_api_error_from_http_status():
    register_auth()
    responses.add(
        responses.POST,
        f"{BASE}/api/Transactions/CancelOrder",
        json={"message": "server boom"},
        status=500,
    )
    client = make_client()
    with pytest.raises(PesapalAPIError) as exc:
        client.cancel_order("ot-x")
    assert exc.value.status_code == 500


@responses.activate
def test_null_error_object_is_not_an_error():
    register_auth()
    responses.add(
        responses.POST,
        f"{BASE}/api/Transactions/CancelOrder",
        json={"status": "200", "error": None},
        status=200,
    )
    client = make_client()
    assert client.cancel_order("ot-ok")["status"] == "200"
