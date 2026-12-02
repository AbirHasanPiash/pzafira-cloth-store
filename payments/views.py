"""SSLCommerz checkout: open a payment session, then turn confirmed payments into orders.

Nothing the browser sends decides what is charged or what is ordered:

* the amount is worked out from the signed-in shopper's own cart;
* every callback must carry a valid SSLCommerz signature;
* the payment is confirmed again with SSLCommerz's validation API;
* the order is created once per transaction id, and only if the amount paid
  matches what the cart costs.
"""

import logging
import secrets
from datetime import timedelta
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.http import HttpResponseRedirect
from django.utils import timezone
from rest_framework import status
from rest_framework.decorators import api_view, authentication_classes, permission_classes
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response

from cart.models import CartItem
from orders.models import Order
from orders.pricing import amount_due, cart_subtotal
from orders.services import CheckoutError, place_paid_order

from . import gateway
from .models import TemporaryAddress

logger = logging.getLogger(__name__)

# Order.shipping_address holds at most 255 characters.
MAX_SHIPPING_ADDRESS = 255
# SSLCommerz sessions expire long before this; older attempts are abandoned.
PENDING_TTL = timedelta(days=1)


class PaymentRejected(Exception):
    """A callback that must not create an order."""

    def __init__(self, reason: str, *, public: str = "Payment could not be confirmed.", retryable: bool = False):
        super().__init__(reason)
        self.public = public
        self.retryable = retryable


def new_tran_id(cart_id: int) -> str:
    """A fresh id for every payment attempt (SSLCommerz allows 30 characters)."""
    return f"PZ{cart_id}-{secrets.token_hex(8)}"


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def initiate_payment(request):
    """Open an SSLCommerz session for the signed-in shopper's own cart.

    Any amount, cartId or totalItems in the request is ignored.
    """
    user = request.user
    address = str(request.data.get("address") or "").strip()
    city = str(request.data.get("city") or "").strip()
    country = str(request.data.get("country") or "").strip()
    if not (address and city and country):
        return Response({"error": "Address, city and country are required."}, status=status.HTTP_400_BAD_REQUEST)
    if len(city) > 100 or len(country) > 100 or len(f"{address}, {city}, {country}") > MAX_SHIPPING_ADDRESS:
        return Response({"error": "The address is too long."}, status=status.HTTP_400_BAD_REQUEST)

    items = list(CartItem.objects.select_related("variant").filter(cart__user=user))
    if not items:
        return Response({"error": "Your cart is empty."}, status=status.HTTP_400_BAD_REQUEST)
    for item in items:
        if item.quantity > item.variant.stock:
            return Response(
                {"error": f"Not enough stock for {item.variant}. Available: {item.variant.stock}"},
                status=status.HTTP_400_BAD_REQUEST,
            )

    cart_id = items[0].cart_id
    amount = amount_due(cart_subtotal(items))
    tran_id = new_tran_id(cart_id)

    # TemporaryAddress doubles as the pending-payment record: unique_id holds
    # the tran_id, so the callback knows whose payment it is and where to ship.
    TemporaryAddress.objects.filter(user=user, created_at__lt=timezone.now() - PENDING_TTL).delete()
    TemporaryAddress.objects.create(
        user=user, cart_id=cart_id, unique_id=tran_id, address=address, city=city, country=country
    )

    post_body = {
        'total_amount': f"{amount:.2f}",
        'currency': 'BDT',
        'tran_id': tran_id,
        'success_url': f"{settings.BACKEND_URL}/payment/api/success/",
        'fail_url': f"{settings.BACKEND_URL}/payment/api/fail/",
        'cancel_url': f"{settings.BACKEND_URL}/payment/api/cancel/",
        'ipn_url': f"{settings.BACKEND_URL}/payment/api/ipn/",
        'emi_option': 0,
        'cus_name': f"{user.first_name} {user.last_name}".strip() or user.email,
        'cus_email': user.email,
        'cus_phone': user.phone or "01234567891",
        'cus_add1': address,
        'cus_city': city,
        'cus_country': country,
        'shipping_method': "NO",
        'multi_card_name': "",
        'num_of_item': sum(item.quantity for item in items),
        'product_name': "Clothing & Lifestyle Products",
        'product_category': "General",
        'product_profile': "general"
    }

    try:
        payment_url = gateway.create_session(post_body)
    except gateway.GatewayError as exc:
        logger.warning("Payment session %s failed: %s", tran_id, exc)
        TemporaryAddress.objects.filter(unique_id=tran_id).delete()
        return Response({"error": "Payment initiation failed"}, status=status.HTTP_502_BAD_GATEWAY)

    return Response({"payment_url": payment_url})


def settle_payment(data) -> tuple[Order, bool]:
    """Verify a gateway callback and create its order. Raises PaymentRejected."""
    # The gateway, not the shopper, calls this, so the signature is the only
    # proof the callback is genuine.
    if not gateway.has_valid_signature(data):
        raise PaymentRejected("invalid signature", public="Invalid payment signature.")

    tran_id = data.get("tran_id")
    val_id = data.get("val_id")
    if data.get("status") != "VALID" or not tran_id or not val_id:
        raise PaymentRejected(f"payment not completed (status {data.get('status')})")

    existing = Order.objects.filter(tran_id=tran_id).first()
    if existing:
        return existing, False  # settled by the other callback already, or a replay

    pending = TemporaryAddress.objects.select_related("user").filter(unique_id=tran_id).first()
    if pending is None:
        raise PaymentRejected(f"unknown transaction {tran_id}")

    try:
        confirmation = gateway.validate_payment(val_id)
    except gateway.GatewayError as exc:
        raise PaymentRejected(f"validation unavailable: {exc}", retryable=True) from exc

    if confirmation.get("status") not in ("VALID", "VALIDATED"):
        raise PaymentRejected(f"SSLCommerz did not confirm {tran_id} (status {confirmation.get('status')})")
    if confirmation.get("tran_id") != tran_id:
        raise PaymentRejected(f"validation of {val_id} belongs to another transaction")
    currency = confirmation.get("currency_type") or confirmation.get("currency")
    if currency != "BDT":
        raise PaymentRejected(f"unexpected currency {currency} for {tran_id}")
    try:
        amount_paid = Decimal(str(confirmation.get("currency_amount") or confirmation.get("amount")))
    except InvalidOperation as exc:
        raise PaymentRejected(f"unreadable amount for {tran_id}") from exc

    try:
        order, created = place_paid_order(
            user=pending.user,
            tran_id=tran_id,
            shipping_address=f"{pending.address}, {pending.city}, {pending.country}",
            amount_paid=amount_paid,
        )
    except CheckoutError as exc:
        # The money was taken but there is no order: refund it or place the order by hand.
        logger.error(
            "Paid without an order: tran_id=%s val_id=%s bank_tran_id=%s amount=%s reason=%s",
            tran_id, val_id, confirmation.get("bank_tran_id"), amount_paid, exc,
        )
        raise PaymentRejected(f"checkout failed after payment: {exc}", public="Checkout failed after payment.") from exc

    pending.delete()
    return order, created


@api_view(['POST'])
@authentication_classes([])
@permission_classes([AllowAny])
def payment_success(request):
    """SSLCommerz sends the shopper's browser here after a successful payment."""
    try:
        settle_payment(request.data)
    except PaymentRejected as exc:
        logger.warning("Rejected payment success callback: %s", exc)
        return Response({"error": exc.public}, status=status.HTTP_400_BAD_REQUEST)
    return HttpResponseRedirect(f"{settings.FRONTEND_URL}/payment/success/")


@api_view(['POST'])
@authentication_classes([])
@permission_classes([AllowAny])
def payment_ipn(request):
    """SSLCommerz's server-to-server notice, so an order is placed even if the shopper never comes back."""
    if request.data.get("status") != "VALID":
        return Response({"status": "ignored"})
    try:
        settle_payment(request.data)
    except PaymentRejected as exc:
        logger.warning("Rejected payment IPN: %s", exc)
        code = status.HTTP_503_SERVICE_UNAVAILABLE if exc.retryable else status.HTTP_400_BAD_REQUEST
        return Response({"status": "rejected", "error": exc.public}, status=code)
    return Response({"status": "ok"})


def forget_attempt(data) -> None:
    """Drop the pending record of a failed or cancelled payment, if SSLCommerz signed the notice."""
    tran_id = data.get("tran_id")
    if tran_id and gateway.has_valid_signature(data):
        TemporaryAddress.objects.filter(unique_id=tran_id).delete()


@api_view(['POST'])
@authentication_classes([])
@permission_classes([AllowAny])
def payment_cancel(request):
    forget_attempt(request.data)
    return HttpResponseRedirect(f"{settings.FRONTEND_URL}/payment/cancel/")


@api_view(['POST'])
@authentication_classes([])
@permission_classes([AllowAny])
def payment_fail(request):
    forget_attempt(request.data)
    return HttpResponseRedirect(f"{settings.FRONTEND_URL}/payment/fail/")
