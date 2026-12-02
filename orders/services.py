"""Turning a paid-for cart into an order."""

from decimal import Decimal

from django.db import transaction

from cart.models import Cart, CartItem
from products.models import ProductVariant

from .models import Order, OrderItem
from .pricing import amount_due, cart_subtotal


class CheckoutError(Exception):
    """The cart cannot become an order: it is empty, short of stock, or not what was paid for."""


@transaction.atomic
def place_paid_order(*, user, tran_id: str, shipping_address: str, amount_paid: Decimal) -> tuple[Order, bool]:
    """Create the order for a confirmed payment, once per transaction id.

    Only the payment callbacks call this, after SSLCommerz has confirmed the
    payment. Returns (order, created): a repeated callback gets the existing
    order back and changes nothing.
    """
    # Lock the shopper's cart first. Two callbacks for the same payment (the
    # browser redirect and the IPN) queue here, so the duplicate check below
    # sees the other one's committed order instead of racing it.
    cart = Cart.objects.select_for_update().filter(user=user).first()

    existing = Order.objects.filter(tran_id=tran_id).first()
    if existing:
        return existing, False

    if cart is None:
        raise CheckoutError("Cart not found.")

    items = list(
        CartItem.objects.select_related("variant", "variant__product", "variant__color", "variant__size")
        .select_for_update(of=("self", "variant"))
        .filter(cart=cart)
    )
    if not items:
        raise CheckoutError("Cart is empty.")

    # Check everything before writing anything.
    for item in items:
        if item.quantity > item.variant.stock:
            raise CheckoutError(f"Not enough stock for {item.variant}. Available: {item.variant.stock}")

    subtotal = cart_subtotal(items)
    due = amount_due(subtotal)
    if amount_paid != due:
        # The cart changed after the payment started, or the payment was tampered with.
        raise CheckoutError(f"Paid {amount_paid} BDT but the cart costs {due} BDT.")

    order = Order.objects.create(
        user=user,
        total_price=subtotal,
        payment_status="paid",
        status="processing",
        tran_id=tran_id,
        shipping_address=shipping_address,
    )
    OrderItem.objects.bulk_create(
        OrderItem(order=order, variant=item.variant, quantity=item.quantity, price=item.variant.price)
        for item in items
    )
    for item in items:
        item.variant.stock -= item.quantity
    ProductVariant.objects.bulk_update([item.variant for item in items], ["stock"])
    CartItem.objects.filter(pk__in=[item.pk for item in items]).delete()
    return order, True
