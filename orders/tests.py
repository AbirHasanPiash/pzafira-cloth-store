"""Orders come only from confirmed payments, and prices match the checkout page."""

from decimal import Decimal

from django.test import SimpleTestCase, TestCase
from rest_framework.test import APITestCase

from cart.models import CartItem
from common.testing import fill_cart, make_user, make_variant

from .models import Order
from .pricing import amount_due
from .services import CheckoutError, place_paid_order


class PricingTests(SimpleTestCase):
    def test_adds_vat_and_the_delivery_charge(self):
        self.assertEqual(amount_due(Decimal("1000.00")), Decimal("1200.00"))

    def test_rounds_vat_half_up_to_the_paisa(self):
        # VAT on 123.45 is 12.345, which rounds to 12.35.
        self.assertEqual(amount_due(Decimal("123.45")), Decimal("235.80"))


class CheckoutEndpointTests(APITestCase):
    def test_a_shopper_cannot_create_a_paid_order_without_paying(self):
        user = make_user()
        fill_cart(user, make_variant(), 1)
        self.client.force_authenticate(user)
        for url in ("/orders/api/orders/checkout/", "/orders/api/orders/"):
            response = self.client.post(url, {"tran_id": "free", "address": "House 1"}, format="json")
            self.assertIn(response.status_code, (404, 405), url)
        self.assertFalse(Order.objects.exists())
        self.assertTrue(CartItem.objects.exists())


class PlacePaidOrderTests(TestCase):
    def setUp(self):
        self.user = make_user()
        self.variant = make_variant(price="500.00", stock=5)
        fill_cart(self.user, self.variant, 2)

    def place(self, amount="1200.00", tran_id="PZ1-a"):
        return place_paid_order(
            user=self.user, tran_id=tran_id, shipping_address="House 1", amount_paid=Decimal(amount)
        )

    def test_a_stock_shortage_writes_nothing(self):
        self.variant.stock = 1
        self.variant.save()
        with self.assertRaises(CheckoutError):
            self.place()
        self.assertFalse(Order.objects.exists())
        self.variant.refresh_from_db()
        self.assertEqual(self.variant.stock, 1)

    def test_a_wrong_amount_writes_nothing(self):
        with self.assertRaises(CheckoutError):
            self.place(amount="1199.99")
        self.assertFalse(Order.objects.exists())
        self.assertTrue(CartItem.objects.exists())

    def test_the_same_transaction_twice_returns_the_first_order(self):
        first, created = self.place()
        again, created_again = self.place()
        self.assertEqual((again.pk, created, created_again), (first.pk, True, False))
        self.assertEqual(Order.objects.count(), 1)
