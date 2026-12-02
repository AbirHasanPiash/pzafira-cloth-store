"""Calls to SSLCommerz, with timeouts and errors that callers can act on.

sslcommerz-lib makes its HTTP calls without a timeout and swallows every
exception (returning None), so only its URLs and its signature check are used.
"""

import logging

import requests
from django.conf import settings
from sslcommerz_lib import SSLCOMMERZ

logger = logging.getLogger(__name__)

TIMEOUT_SECONDS = 15


class GatewayError(Exception):
    """SSLCommerz could not be reached or did not give a usable answer."""


def _client() -> SSLCOMMERZ:
    return SSLCOMMERZ(settings.SSLCOMMERZ)


def create_session(post_body: dict) -> str:
    """Open a payment session and return the URL of SSLCommerz's payment page."""
    client = _client()
    payload = {**post_body, "store_id": client.store_id, "store_passwd": client.store_pass}
    try:
        response = requests.post(client.createSessionUrl, data=payload, timeout=TIMEOUT_SECONDS)
        data = response.json()
    except (requests.RequestException, ValueError) as exc:
        raise GatewayError("could not reach SSLCommerz") from exc
    if not isinstance(data, dict) or data.get("status") != "SUCCESS" or not data.get("GatewayPageURL"):
        reason = data.get("failedreason") if isinstance(data, dict) else None
        raise GatewayError(reason or "SSLCommerz refused the session")
    return data["GatewayPageURL"]


def validate_payment(val_id: str) -> dict:
    """Ask SSLCommerz's validation API whether a payment really went through."""
    client = _client()
    params = {
        "val_id": val_id,
        "store_id": client.store_id,
        "store_passwd": client.store_pass,
        "format": "json",
    }
    try:
        response = requests.get(client.validation_url, params=params, timeout=TIMEOUT_SECONDS)
        data = response.json()
    except (requests.RequestException, ValueError) as exc:
        raise GatewayError("could not reach the SSLCommerz validation API") from exc
    if not isinstance(data, dict):
        raise GatewayError("unexpected answer from the SSLCommerz validation API")
    return data


def has_valid_signature(data) -> bool:
    """True when a callback was signed with this store's password."""
    try:
        return bool(_client().hash_validate_ipn(data))
    except (KeyError, AttributeError, TypeError):
        # verify_key named a field the callback does not carry.
        return False
