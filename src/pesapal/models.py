"""Typed request/response models for the Pesapal SDK.

These :mod:`dataclasses` are convenience helpers. Every client method also
accepts a plain ``dict`` if you prefer to build payloads yourself.
"""

from __future__ import annotations

import uuid
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, Optional


def _new_uuid() -> str:
    return str(uuid.uuid4())


@dataclass
class BillingAddress:
    """Customer billing information attached to an order."""

    email_address: Optional[str] = None
    phone_number: Optional[str] = None
    country_code: Optional[str] = None
    first_name: Optional[str] = None
    middle_name: Optional[str] = None
    last_name: Optional[str] = None
    line_1: Optional[str] = None
    line_2: Optional[str] = None
    city: Optional[str] = None
    state: Optional[str] = None
    postal_code: Optional[str] = None
    zip_code: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return {k: ("" if v is None else v) for k, v in asdict(self).items()}


@dataclass
class OrderRequest:
    """Payload for ``SubmitOrderRequest``.

    ``notification_id`` is the IPN id returned by :meth:`PesapalClient.register_ipn`.
    """

    amount: float
    currency: str
    description: str
    callback_url: str
    notification_id: str
    billing_address: BillingAddress
    id: str = field(default_factory=_new_uuid)
    redirect_mode: str = ""
    branch: Optional[str] = None
    cancellation_url: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        payload: Dict[str, Any] = {
            "id": self.id,
            "currency": self.currency,
            "amount": self.amount,
            "description": self.description,
            "callback_url": self.callback_url,
            "redirect_mode": self.redirect_mode,
            "notification_id": self.notification_id,
            "billing_address": self.billing_address.to_dict(),
        }
        if self.branch is not None:
            payload["branch"] = self.branch
        if self.cancellation_url is not None:
            payload["cancellation_url"] = self.cancellation_url
        return payload


@dataclass
class MobileMoneyResult:
    """Result of the Selenium-driven mobile money flow."""

    success: bool
    tracking_id: Optional[str] = None
    response_id: Optional[str] = None
    final_url: Optional[str] = None
    error: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)
