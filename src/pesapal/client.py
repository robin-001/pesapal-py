"""Synchronous client for the Pesapal API v3."""

from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional, Union

import requests

from .exceptions import (
    PesapalAPIError,
    PesapalAuthError,
    PesapalConfigError,
)
from .models import MobileMoneyResult, OrderRequest

#: Base URL for the Pesapal production environment.
PRODUCTION_BASE_URL = "https://pay.pesapal.com/v3"
#: Base URL for the Pesapal sandbox/demo environment.
SANDBOX_BASE_URL = "https://cybqa.pesapal.com/pesapalv3"

PayloadType = Union[Dict[str, Any], OrderRequest]


class PesapalClient:
    """A thin, typed wrapper around the Pesapal REST API.

    Example::

        from pesapal import PesapalClient, OrderRequest, BillingAddress

        client = PesapalClient("consumer_key", "consumer_secret", sandbox=True)
        ipn = client.register_ipn("https://example.com/ipn", "POST")
        order = OrderRequest(
            amount=1000,
            currency="UGX",
            description="Test payment",
            callback_url="https://example.com/callback",
            notification_id=ipn["ipn_id"],
            billing_address=BillingAddress(
                email_address="customer@example.com",
                phone_number="0775000000",
                country_code="UG",
                first_name="Jane",
                last_name="Doe",
            ),
        )
        submitted = client.submit_order(order)
        status = client.get_transaction_status(submitted["order_tracking_id"])
    """

    def __init__(
        self,
        consumer_key: str,
        consumer_secret: str,
        *,
        sandbox: bool = False,
        base_url: Optional[str] = None,
        timeout: int = 30,
        session: Optional[requests.Session] = None,
    ) -> None:
        if not consumer_key or not consumer_secret:
            raise PesapalConfigError(
                "consumer_key and consumer_secret are required."
            )

        self.consumer_key = consumer_key
        self.consumer_secret = consumer_secret
        self.base_url = (
            base_url
            or (SANDBOX_BASE_URL if sandbox else PRODUCTION_BASE_URL)
        ).rstrip("/")
        self.timeout = timeout
        self.session = session or requests.Session()

        self._token: Optional[str] = None
        self._token_expiry: Optional[datetime] = None

    # ------------------------------------------------------------------
    # Construction from environment
    # ------------------------------------------------------------------
    @classmethod
    def from_env(
        cls,
        *,
        sandbox: bool = False,
        dotenv_path: Optional[str] = None,
        load_dotenv: bool = True,
        **kwargs: Any,
    ) -> "PesapalClient":
        """Build a client from environment variables.

        Reads the following variables (optionally loaded from a ``.env`` file)::

            PESAPAL_CONSUMER_KEY
            PESAPAL_CONSUMER_SECRET
            PESAPAL_PRODUCTION_BASE_URL   (optional)
            PESAPAL_SANDBOX_BASE_URL      (optional)

        Args:
            sandbox: Use the sandbox base URL when ``True``.
            dotenv_path: Optional explicit path to a ``.env`` file.
            load_dotenv: When ``True`` (default), attempt to load a ``.env``
                file using ``python-dotenv`` if it is installed.
            **kwargs: Forwarded to :class:`PesapalClient` (e.g. ``timeout``).
        """
        if load_dotenv:
            try:
                from dotenv import load_dotenv as _load_dotenv

                _load_dotenv(dotenv_path)
            except ImportError:
                if dotenv_path:
                    raise PesapalConfigError(
                        "python-dotenv is required to load a .env file. "
                        'Install it with: pip install python-dotenv'
                    )

        consumer_key = os.getenv("PESAPAL_CONSUMER_KEY")
        consumer_secret = os.getenv("PESAPAL_CONSUMER_SECRET")
        if not consumer_key or not consumer_secret:
            raise PesapalConfigError(
                "PESAPAL_CONSUMER_KEY and PESAPAL_CONSUMER_SECRET must be set "
                "in the environment or a .env file."
            )

        base_url = kwargs.pop("base_url", None)
        if base_url is None:
            if sandbox:
                base_url = os.getenv("PESAPAL_SANDBOX_BASE_URL") or SANDBOX_BASE_URL
            else:
                base_url = (
                    os.getenv("PESAPAL_PRODUCTION_BASE_URL") or PRODUCTION_BASE_URL
                )

        return cls(
            consumer_key,
            consumer_secret,
            sandbox=sandbox,
            base_url=base_url,
            **kwargs,
        )

    # ------------------------------------------------------------------
    # Authentication
    # ------------------------------------------------------------------
    def authenticate(self) -> str:
        """Request a fresh bearer token and cache it. Returns the token."""
        url = f"{self.base_url}/api/Auth/RequestToken"
        try:
            resp = self.session.post(
                url,
                json={
                    "consumer_key": self.consumer_key,
                    "consumer_secret": self.consumer_secret,
                },
                headers={
                    "Accept": "application/json",
                    "Content-Type": "application/json",
                },
                timeout=self.timeout,
            )
        except requests.RequestException as exc:
            raise PesapalAuthError(f"Authentication request failed: {exc}") from exc

        data = self._safe_json(resp)
        token = data.get("token")
        if not token:
            raise PesapalAuthError(
                f"No token returned by Pesapal: {data.get('error') or data}"
            )

        self._token = token
        self._token_expiry = self._parse_expiry(data.get("expiryDate"))
        return token

    @property
    def token(self) -> Optional[str]:
        """The currently cached token (may be ``None`` or expired)."""
        return self._token

    def _ensure_token(self) -> str:
        """Return a valid token, authenticating/refreshing if necessary."""
        if self._token is None:
            return self.authenticate()
        if self._token_expiry is not None:
            now = datetime.now(timezone.utc)
            if now >= self._token_expiry - timedelta(seconds=60):
                return self.authenticate()
        return self._token

    # ------------------------------------------------------------------
    # IPN registration (needed to obtain a notification_id for orders)
    # ------------------------------------------------------------------
    def register_ipn(
        self, url: str, ipn_notification_type: str = "POST"
    ) -> Dict[str, Any]:
        """Register an Instant Payment Notification (IPN) URL.

        Returns the decoded response containing the ``ipn_id``.
        """
        return self._request(
            "POST",
            "/api/URLSetup/RegisterIPN",
            json={"url": url, "ipn_notification_type": ipn_notification_type},
        )

    def get_ipn_list(self) -> Any:
        """Return the list of IPN URLs registered for this merchant."""
        return self._request("GET", "/api/URLSetup/GetIpnList")

    # ------------------------------------------------------------------
    # Orders
    # ------------------------------------------------------------------
    def submit_order(self, order: PayloadType) -> Dict[str, Any]:
        """Submit an order request.

        Accepts an :class:`OrderRequest` or a raw ``dict``. Returns the decoded
        response which includes ``order_tracking_id``, ``merchant_reference``
        and ``redirect_url``.
        """
        payload = order.to_dict() if isinstance(order, OrderRequest) else order
        return self._request(
            "POST", "/api/Transactions/SubmitOrderRequest", json=payload
        )

    def get_transaction_status(self, order_tracking_id: str) -> Dict[str, Any]:
        """Fetch the status of a transaction by its order tracking id."""
        return self._request(
            "GET",
            "/api/Transactions/GetTransactionStatus",
            params={"orderTrackingId": order_tracking_id},
        )

    def refund(
        self,
        confirmation_code: str,
        amount: Union[str, float],
        username: str,
        remarks: str,
    ) -> Dict[str, Any]:
        """Request a refund for a completed transaction."""
        return self._request(
            "POST",
            "/api/Transactions/RefundRequest",
            json={
                "confirmation_code": confirmation_code,
                "amount": str(amount),
                "username": username,
                "remarks": remarks,
            },
        )

    def cancel_order(self, order_tracking_id: str) -> Dict[str, Any]:
        """Cancel a pending order by its order tracking id."""
        return self._request(
            "POST",
            "/api/Transactions/CancelOrder",
            json={"order_tracking_id": order_tracking_id},
        )

    # ------------------------------------------------------------------
    # Mobile money (Selenium helper, optional dependency)
    # ------------------------------------------------------------------
    def initiate_mobile_money_payment(
        self, redirect_url: str, **kwargs: Any
    ) -> MobileMoneyResult:
        """Drive the hosted Pesapal iframe to trigger a mobile-money STK push.

        Uses the ``redirect_url`` returned by :meth:`submit_order`. The phone
        number is already prepopulated on the hosted form, so it is not filled
        here. Requires the optional ``mobilemoney`` extra (Selenium + Chrome).

        Additional keyword arguments are forwarded to
        :func:`pesapal.mobile_money.initiate_mobile_money_payment`.
        """
        from .mobile_money import initiate_mobile_money_payment

        return initiate_mobile_money_payment(redirect_url, **kwargs)

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------
    def _request(
        self,
        method: str,
        path: str,
        *,
        json: Optional[Dict[str, Any]] = None,
        params: Optional[Dict[str, Any]] = None,
    ) -> Any:
        token = self._ensure_token()
        url = f"{self.base_url}{path}"
        headers = {
            "Accept": "application/json",
            "Content-Type": "application/json",
            "Authorization": f"Bearer {token}",
        }
        try:
            resp = self.session.request(
                method,
                url,
                json=json,
                params=params,
                headers=headers,
                timeout=self.timeout,
            )
        except requests.RequestException as exc:
            raise PesapalAPIError(f"Request to {path} failed: {exc}") from exc

        data = self._safe_json(resp)
        self._raise_for_pesapal_error(resp, data)
        return data

    def _safe_json(self, resp: requests.Response) -> Any:
        try:
            return resp.json()
        except ValueError:
            raise PesapalAPIError(
                "Pesapal returned a non-JSON response.",
                status_code=resp.status_code,
                response=resp.text,
            )

    def _raise_for_pesapal_error(
        self, resp: requests.Response, data: Any
    ) -> None:
        # Pesapal returns HTTP 200 even for logical errors, signalling them via
        # a non-null ``error`` object, so we inspect both.
        error = data.get("error") if isinstance(data, dict) else None
        has_error = bool(error) and any(
            error.get(k) for k in ("error_type", "code", "message")
        ) if isinstance(error, dict) else bool(error)

        if resp.status_code >= 400 or has_error:
            message = "Pesapal API error"
            if isinstance(error, dict) and error.get("message"):
                message = str(error["message"])
            elif isinstance(data, dict) and data.get("message"):
                message = str(data["message"])
            raise PesapalAPIError(
                message,
                status_code=resp.status_code,
                error=error,
                response=data,
            )

    @staticmethod
    def _parse_expiry(value: Optional[str]) -> Optional[datetime]:
        if not value:
            return None
        text = value.strip()
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        try:
            dt = datetime.fromisoformat(text)
        except ValueError:
            # Trim fractional seconds beyond microsecond precision if present.
            try:
                head, _, tail = text.partition(".")
                dt = datetime.fromisoformat(head)
            except ValueError:
                return None
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
