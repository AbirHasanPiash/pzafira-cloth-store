"""Small factories shared by the test suites."""

from decimal import Decimal

from cart.models import Cart, CartItem
from products.models import Brand, Category, Color, Product, ProductVariant, Size
from users.models import User


def make_user(email="shopper@example.com", **extra):
    return User.objects.create_user(
        email=email,
        password="a-long-test-password",
        first_name="Test",
        last_name="Shopper",
        is_active=True,
        **extra,
    )


def make_variant(price="500.00", stock=5, name="Linen Shirt"):
    product = Product.objects.create(
        name=name,
        description="Test product",
        category=Category.objects.get_or_create(name="Shirts")[0],
        brand=Brand.objects.get_or_create(name="Pzafira")[0],
    )
    return ProductVariant.objects.create(
        product=product,
        color=Color.objects.get_or_create(name="Blue")[0],
        size=Size.objects.get_or_create(name="M")[0],
        stock=stock,
        price=Decimal(price),
    )


def fill_cart(user, variant, quantity):
    cart, _ = Cart.objects.get_or_create(user=user)
    return CartItem.objects.create(cart=cart, variant=variant, quantity=quantity)
