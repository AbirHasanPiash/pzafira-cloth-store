"""The payment flow: what is charged, and when an order may be created."""

import hashlib
import threading
from decimal import Decimal
from unittest import mock, skipUnless

from django.conf import settings
from django.db import connection
from django.test import TransactionTestCase
from rest_framework.test import APITestCase

from cart.models import CartItem
from common.testing import fill_cart, make_user, make_variant
from orders.models import Order
from orders.services import place_paid_order

from . import gateway
from .models import TemporaryAddress

INITIATE = "/payment/api/initiate/"
SUCCESS = "/payment/api/success/"
IPN = "/payment/api/ipn/"
FAIL = "/payment/api/fail/"
CANCEL = "/payment/api/cancel/"


def signed(fields: dict) -> dict:
    """A callback body signed the way SSLCommerz signs it, with this store's password."""
    keys = sorted(fields)
    params = {key: fields[key] for key in keys}
    params["store_passwd"] = hashlib.md5(settings.SSLCOMMERZ["store_pass"].encode()).hexdigest()
    hash_string = "&".join(f"{key}={params[key]}" for key in sorted(params))
    return {**fields, "verify_key": ",".join(keys), "verify_sign": hashlib.md5(hash_string.encode()).hexdigest()}


class InitiatePaymentTests(APITestCase):
    def setUp(self):
        self.user = make_user()
        self.variant = make_variant(price="500.00", stock=5)
        # 2 x 500 = 1,000, + 10% VAT + 100 delivery = 1,200
        self.item = fill_cart(self.user, self.variant, 2)
        self.client.force_authenticate(self.user)
        self.address = {"address": "House 1, Road 2", "city": "Dhaka", "country": "Bangladesh"}

    def initiate(self, **extra):
        with mock.patch.object(gateway, "create_session", return_value="https://sandbox.sslcommerz.com/pay") as create:
            response = self.client.post(INITIATE, {**self.address, **extra}, format="json")
        return response, create

    def test_charges_what_the_cart_costs_not_what_the_client_says(self):
        response, create = self.initiate(amount="1.00", totalItems=99)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, {"payment_url": "https://sandbox.sslcommerz.com/pay"})
        body = create.call_args.args[0]
        self.assertEqual(body["total_amount"], "1200.00")
        self.assertEqual(body["currency"], "BDT")
        self.assertEqual(body["num_of_item"], 2)
        self.assertTrue(body["ipn_url"].endswith("/payment/api/ipn/"))

    def test_records_the_attempt_under_its_transaction_id(self):
        _, create = self.initiate()
        pending = TemporaryAddress.objects.get(unique_id=create.call_args.args[0]["tran_id"])
        self.assertEqual((pending.user, pending.cart_id, pending.city), (self.user, self.item.cart_id, "Dhaka"))

    def test_each_attempt_gets_its_own_transaction_id(self):
        _, first = self.initiate()
        _, second = self.initiate()
        first_id, second_id = first.call_args.args[0]["tran_id"], second.call_args.args[0]["tran_id"]
        self.assertNotEqual(first_id, second_id)
        self.assertLessEqual(len(first_id), 30)  # SSLCommerz's limit

    def test_pays_for_the_shoppers_own_cart_only(self):
        other = make_user("other@example.com")
        other_item = fill_cart(other, make_variant(price="9000.00", name="Wool Coat"), 1)
        _, create = self.initiate(cartId=other_item.cart_id)
        self.assertEqual(create.call_args.args[0]["total_amount"], "1200.00")
        self.assertEqual(TemporaryAddress.objects.get().cart_id, self.item.cart_id)

    def test_requires_a_signed_in_shopper(self):
        self.client.force_authenticate(None)
        response, create = self.initiate()
        self.assertEqual(response.status_code, 401)
        create.assert_not_called()

    def test_rejects_an_empty_cart(self):
        self.item.delete()
        response, create = self.initiate()
        self.assertEqual(response.status_code, 400)
        create.assert_not_called()

    def test_rejects_a_cart_short_of_stock(self):
        self.variant.stock = 1
        self.variant.save()
        response, create = self.initiate()
        self.assertEqual(response.status_code, 400)
        create.assert_not_called()

    def test_requires_a_full_address(self):
        with mock.patch.object(gateway, "create_session") as create:
            response = self.client.post(INITIATE, {"address": "House 1"}, format="json")
        self.assertEqual(response.status_code, 400)
        create.assert_not_called()

    def test_rejects_an_address_too_long_to_store(self):
        response, create = self.initiate(address="x" * 250)
        self.assertEqual(response.status_code, 400)
        create.assert_not_called()

    def test_a_gateway_failure_leaves_nothing_pending(self):
        with self.assertLogs("payments.views", level="WARNING"):
            with mock.patch.object(gateway, "create_session", side_effect=gateway.GatewayError("down")):
                response = self.client.post(INITIATE, self.address, format="json")
        self.assertEqual(response.status_code, 502)
        self.assertFalse(TemporaryAddress.objects.exists())


class PaymentCallbackTests(APITestCase):
    TRAN_ID = "PZ1-0123456789abcdef"

    def setUp(self):
        self.user = make_user()
        self.variant = make_variant(price="500.00", stock=5)
        self.item = fill_cart(self.user, self.variant, 2)  # 1,200.00 due
        TemporaryAddress.objects.create(
            user=self.user, cart_id=self.item.cart_id, unique_id=self.TRAN_ID,
            address="House 1", city="Dhaka", country="Bangladesh",
        )
        # What SSLCommerz's validation API answers for this payment.
        self.validation = {
            "status": "VALID", "tran_id": self.TRAN_ID, "val_id": "VAL1", "bank_tran_id": "BANK1",
            "amount": "1200.00", "currency": "BDT", "currency_type": "BDT", "currency_amount": "1200.00",
        }

    def callback(self, url=SUCCESS, **overrides):
        fields = {"status": "VALID", "tran_id": self.TRAN_ID, "val_id": "VAL1", "amount": "1200.00", "currency": "BDT"}
        fields.update(overrides)
        with mock.patch.object(gateway, "validate_payment", return_value=self.validation) as validate:
            response = self.client.post(url, signed(fields))
        return response, validate

    def assertRejected(self, url=SUCCESS, status_code=400, **overrides):
        with self.assertLogs("payments.views", level="WARNING"):
            response, validate = self.callback(url, **overrides)
        self.assertEqual(response.status_code, status_code)
        self.assertFalse(Order.objects.exists())
        return validate

    def test_a_confirmed_payment_becomes_one_paid_order(self):
        response, validate = self.callback()
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response["Location"].endswith("/payment/success/"))
        validate.assert_called_once_with("VAL1")
        order = Order.objects.get(tran_id=self.TRAN_ID)
        self.assertEqual((order.user, order.payment_status, order.total_price), (self.user, "paid", Decimal("1000.00")))
        self.assertEqual(order.shipping_address, "House 1, Dhaka, Bangladesh")
        self.assertEqual(list(order.items.values_list("quantity", "price")), [(2, Decimal("500.00"))])
        self.variant.refresh_from_db()
        self.assertEqual(self.variant.stock, 3)
        self.assertFalse(CartItem.objects.exists())
        self.assertFalse(TemporaryAddress.objects.exists())

    def test_a_replayed_callback_creates_nothing_more(self):
        self.callback()
        response, validate = self.callback()
        self.assertEqual(response.status_code, 302)
        validate.assert_not_called()
        self.assertEqual(Order.objects.count(), 1)
        self.variant.refresh_from_db()
        self.assertEqual(self.variant.stock, 3)

    def test_a_callback_edited_after_signing_is_rejected(self):
        body = signed({"status": "VALID", "tran_id": self.TRAN_ID, "val_id": "VAL1", "amount": "1200.00"})
        body["amount"] = "1.00"
        with self.assertLogs("payments.views", level="WARNING"), mock.patch.object(gateway, "validate_payment") as validate:
            response = self.client.post(SUCCESS, body)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data, {"error": "Invalid payment signature."})
        validate.assert_not_called()
        self.assertFalse(Order.objects.exists())

    def test_an_unsigned_callback_is_rejected(self):
        with self.assertLogs("payments.views", level="WARNING"), mock.patch.object(gateway, "validate_payment") as validate:
            response = self.client.post(SUCCESS, {"status": "VALID", "tran_id": self.TRAN_ID, "val_id": "VAL1"})
        self.assertEqual(response.status_code, 400)
        validate.assert_not_called()
        self.assertFalse(Order.objects.exists())

    def test_a_payment_sslcommerz_does_not_confirm_is_rejected(self):
        self.validation = {"status": "INVALID_TRANSACTION"}
        self.assertRejected()
        self.assertTrue(CartItem.objects.exists())

    def test_an_underpayment_is_rejected(self):
        self.validation.update(amount="1.00", currency_amount="1.00")
        self.assertRejected()
        self.variant.refresh_from_db()
        self.assertEqual(self.variant.stock, 5)

    def test_items_added_after_paying_are_not_given_away(self):
        fill_cart(self.user, make_variant(price="800.00", name="Silk Scarf"), 1)
        self.assertRejected()

    def test_a_validation_for_another_transaction_is_rejected(self):
        self.validation["tran_id"] = "PZ9-ffffffffffffffff"
        self.assertRejected()

    def test_a_payment_in_another_currency_is_rejected(self):
        self.validation.update(currency="USD", currency_type="USD")
        self.assertRejected()

    def test_an_unknown_transaction_is_rejected(self):
        validate = self.assertRejected(tran_id="PZ1-notstartedhere")
        validate.assert_not_called()

    def test_stock_sold_out_after_paying_is_logged_for_a_refund(self):
        self.variant.stock = 1
        self.variant.save()
        with self.assertLogs("payments.views", level="ERROR") as logs:
            response, _ = self.callback()
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data, {"error": "Checkout failed after payment."})
        self.assertIn("Paid without an order", logs.output[0])
        self.assertFalse(Order.objects.exists())

    def test_the_ipn_places_the_order_and_the_browser_redirect_then_finds_it(self):
        response, _ = self.callback(url=IPN)
        self.assertEqual((response.status_code, response.data["status"]), (200, "ok"))
        response, validate = self.callback(url=SUCCESS)
        self.assertEqual(response.status_code, 302)
        validate.assert_not_called()
        self.assertEqual(Order.objects.count(), 1)

    def test_the_ipn_ignores_payments_that_did_not_go_through(self):
        response, validate = self.callback(url=IPN, status="FAILED")
        self.assertEqual((response.status_code, response.data["status"]), (200, "ignored"))
        validate.assert_not_called()
        self.assertFalse(Order.objects.exists())

    def test_the_ipn_asks_for_a_retry_when_sslcommerz_cannot_be_reached(self):
        body = signed({"status": "VALID", "tran_id": self.TRAN_ID, "val_id": "VAL1"})
        with self.assertLogs("payments.views", level="WARNING"), mock.patch.object(
            gateway, "validate_payment", side_effect=gateway.GatewayError("timeout")
        ):
            response = self.client.post(IPN, body)
        self.assertEqual(response.status_code, 503)
        self.assertFalse(Order.objects.exists())
        self.assertTrue(TemporaryAddress.objects.exists())

    def test_a_signed_cancel_forgets_the_attempt(self):
        response = self.client.post(CANCEL, signed({"status": "CANCELLED", "tran_id": self.TRAN_ID}))
        self.assertEqual(response.status_code, 302)
        self.assertFalse(TemporaryAddress.objects.exists())

    def test_an_unsigned_fail_notice_changes_nothing(self):
        response = self.client.post(FAIL, {"status": "FAILED", "tran_id": self.TRAN_ID})
        self.assertEqual(response.status_code, 302)
        self.assertTrue(TemporaryAddress.objects.exists())


@skipUnless(connection.vendor == "postgresql", "needs PostgreSQL row locks")
class ConcurrentSettlementTests(TransactionTestCase):
    def test_two_callbacks_at_the_same_moment_create_one_order(self):
        user = make_user()
        variant = make_variant(price="500.00", stock=5)
        fill_cart(user, variant, 2)
        barrier = threading.Barrier(2)
        created, errors = [], []

        def settle():
            try:
                barrier.wait(timeout=10)
                _, was_created = place_paid_order(
                    user=user, tran_id="PZ1-race", shipping_address="House 1, Dhaka, Bangladesh",
                    amount_paid=Decimal("1200.00"),
                )
                created.append(was_created)
            except Exception as exc:  # surfaced by the assertion below
                errors.append(exc)
            finally:
                connection.close()

        threads = [threading.Thread(target=settle) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=30)

        self.assertEqual(errors, [])
        self.assertEqual(sorted(created), [False, True])
        self.assertEqual(Order.objects.filter(tran_id="PZ1-race").count(), 1)
        variant.refresh_from_db()
        self.assertEqual(variant.stock, 3)
