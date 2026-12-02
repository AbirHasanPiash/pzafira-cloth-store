"""What a basket costs.

The order confirmation page shows the same breakdown, but the figure worked
out here is the only one that is ever charged.
"""

from decimal import ROUND_HALF_UP, Decimal

VAT_RATE = Decimal("0.10")
DELIVERY_CHARGE = Decimal("100.00")
CENT = Decimal("0.01")


def cart_subtotal(items) -> Decimal:
    """Price x quantity over cart items whose variants are loaded."""
    return sum((item.variant.price * item.quantity for item in items), Decimal("0.00"))


def amount_due(subtotal: Decimal) -> Decimal:
    """Items + 10% VAT + the flat delivery charge."""
    vat = (subtotal * VAT_RATE).quantize(CENT, rounding=ROUND_HALF_UP)
    return (subtotal + vat + DELIVERY_CHARGE).quantize(CENT, rounding=ROUND_HALF_UP)
