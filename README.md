<div align="center">

# PZAFIRA API

**The REST backend for an online clothing store — catalogue, cart, checkout, payments and analytics.**

Built with Django 5.2 and Django REST Framework, deployed serverless on Vercel.

[![Django](https://img.shields.io/badge/Django-5.2-092E20?logo=django&logoColor=white)](https://www.djangoproject.com)
[![DRF](https://img.shields.io/badge/DRF-3.16-A30000?logo=django&logoColor=white)](https://www.django-rest-framework.org)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-336791?logo=postgresql&logoColor=white)](https://www.postgresql.org)
[![JWT](https://img.shields.io/badge/Auth-JWT%20%2B%20Djoser-000000?logo=jsonwebtokens&logoColor=white)](https://djoser.readthedocs.io)
[![Cloudinary](https://img.shields.io/badge/Media-Cloudinary-3448C5?logo=cloudinary&logoColor=white)](https://cloudinary.com)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

[**API Docs (Swagger)**](https://pzafira-cloth-store.vercel.app/swagger/) · [**ReDoc**](https://pzafira-cloth-store.vercel.app/redoc/) · [**Live Storefront**](https://pzafira.vercel.app/) · [**Client Repo**](https://github.com/AbirHasanPiash/pzafira-client)

</div>

---

## Overview

PZAFIRA is the service layer behind a South Asian fashion storefront. It owns every piece of state and every business rule the shop depends on: the product catalogue and its colour/size variant matrix, per-user carts, a transactional checkout that reserves stock under a row lock, SSLCommerz payments with signed callbacks, reviews that feed back into product ratings, and the analytics that drive the admin dashboard.

Authentication is JWT-based with email activation. Every endpoint is self-documenting through Swagger and ReDoc. The companion React client lives in [`pzafira-client`](https://github.com/AbirHasanPiash/pzafira-client).

---

## Features

**Catalogue** — Products with brand, category and target audience (men / women / kids), a unique colour × size variant matrix carrying its own stock, price and SKU, and multiple Cloudinary-hosted images with a designated primary. Search, ordering, and filtering by category, brand, audience, size, colour and price range.

**Accounts** — Custom email-as-username user model. Registration with emailed activation, password reset, profile management and refresh-token blacklisting on logout. Staff-only user administration.

**Cart & checkout** — One cart per user, quantity merging on repeat adds, and stock validation at every write. Checkout runs inside a single transaction that locks the cart rows, validates the whole basket before creating anything, deducts variant stock, and empties the cart.

**Payments** — SSLCommerz session initiation with success, failure and cancellation callbacks. The success callback is verified against the gateway's MD5 signature before an order is created.

**Reviews & wishlist** — One review per customer per product, with `Product.average_rating` recomputed by signal on every save and delete. Wishlists are provisioned automatically on registration.

**Shipping** — Multiple addresses per customer with automatic single-default enforcement.

**Admin analytics** — Order and revenue counts for the trailing week and month, top-rated products, top customers by spend, and four time series for daily/monthly orders and sales.

**Operations** — Order confirmation emails rendered from a template and dispatched only after the transaction commits; auto-generated OpenAPI docs; WhiteNoise static serving; CORS for the browser client.

---

## Tech Stack

| Concern | Choice |
| --- | --- |
| Framework | Django 5.2 · Django REST Framework 3.16 |
| Database | PostgreSQL (`psycopg2-binary`) |
| Auth | SimpleJWT · Djoser · token blacklisting |
| Media | Cloudinary via `django-cloudinary-storage` |
| Payments | SSLCommerz (`sslcommerz-lib`) |
| Docs | drf-yasg — Swagger UI + ReDoc |
| Filtering | `django-filter` · nested routers (`drf-nested-routers`) |
| Static / Deploy | WhiteNoise · Vercel serverless (`@vercel/python`) |
| Config | `python-decouple` |

---

## Architecture

Each domain is a self-contained Django app owning its models, serializers, permissions and routes.

| App | Responsibility |
| --- | --- |
| `users` | Custom user model, activation, profile, logout, admin user management |
| `products` | Category, brand, colour, size, product, variant, image |
| `cart` | Cart and cart items with stock-aware writes |
| `orders` | Order, order items, transactional checkout, confirmation email |
| `payments` | SSLCommerz session and signed callback handling |
| `reviews` | Ratings and comments; maintains `average_rating` |
| `wishlist` | Saved variants, auto-created per user |
| `shipping` | Customer address book |
| `adminuser` | Dashboard KPIs and time-series analytics |
| `common` | Shared pagination |

---

## API Reference

Base URL: `https://pzafira-cloth-store.vercel.app`. Authenticated requests send `Authorization: JWT <access-token>`.

| Group | Endpoints |
| --- | --- |
| **Auth** | `POST /auth/users/` · `POST /auth/jwt/create|refresh|verify/` · `GET /auth/users/me/` · `POST /auth/users/reset_password[_confirm]/` · `POST /auth/users/set_password/` · `GET /auth/activate/{uid}/{token}/` · `POST /auth/logout/` |
| **Profile** | `GET` · `PUT` · `PATCH` · `DELETE /auth/profile/` |
| **Users** (staff) | `/auth/admin/users/` · `/auth/admin/users/{id}/` |
| **Catalogue** | `/products/api/{categories,brands,colors,sizes}/` · `/products/api/products/` · `/products/api/detail-products/` |
| **Nested** | `/products/api/detail-products/{id}/{images,variants,reviews}/` |
| **Cart** | `/cart/api/cart/` · `DELETE /cart/api/cart/clear/` · `/cart/api/cart-items/` |
| **Orders** | `GET /orders/api/orders/` · `POST /orders/api/orders/checkout/` |
| **Payments** | `POST /payment/api/initiate/` · `/payment/api/{success,fail,cancel}/` |
| **Wishlist** | `/wishlist/api/wishlist/` |
| **Shipping** | `/shipping/api/addresses/` |
| **Analytics** (staff) | `/adminuser/api/admin-dashboard/` · `/adminuser/api/{daily,monthly}-{orders,sales}/` |

Catalogue reads are public; writes require staff. Everything else requires authentication and is scoped to the requesting user.

**Filtering** — `/products/api/detail-products/?category=&brand=&target_audience=&variants__size=&variants__color=&min_price=&max_price=&search=&ordering=-created_at`

---

## Getting Started

**Prerequisites:** Python 3.11+, PostgreSQL, and a Cloudinary account.

```bash
git clone https://github.com/AbirHasanPiash/pzafira-cloth-store
cd pzafira-cloth-store

python -m venv env
source env/bin/activate          # Windows: env\Scripts\activate
pip install -r requirements.txt

cp .env.example .env             # then fill in your values

python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

Swagger is then at http://127.0.0.1:8000/swagger/ and the Django admin at `/admin/`.

---

## Configuration

All settings come from the environment via `python-decouple`. See [`.env.example`](.env.example) for the full annotated list.

| Variable | Purpose |
| --- | --- |
| `SECRET_KEY` | Django cryptographic signing key |
| `DEBUG` | `False` in production; also gates the debug toolbar |
| `DB_NAME` · `DB_USER` · `DB_PASSWORD` · `DB_HOST` · `DB_PORT` | PostgreSQL connection |
| `FRONTEND_URL` · `BACKEND_URL` | Payment redirects and gateway callback URLs |
| `FRONTEND_PROTOCOL` · `FRONTEND_DOMAIN` | Djoser activation and reset links |
| `EMAIL_*` · `DEFAULT_FROM_EMAIL` | SMTP transport for transactional mail |
| `cloud_name` · `api_key` · `api_secret` | Cloudinary credentials |
| `SSLCOMMERZ_STORE_ID` · `SSLCOMMERZ_STORE_PASS` · `SSLCOMMERZ_SANDBOX` | Payment gateway; defaults to sandbox |

Browser origins allowed by CORS are listed in `CORS_ALLOWED_ORIGINS` in `PZAFIRA/settings.py`.

---

## Deployment

Vercel builds `PZAFIRA/wsgi.py` with `@vercel/python` per `vercel.json` and routes all traffic to it. Set every variable above in the project's environment, then run `python manage.py collectstatic` before deploying — WhiteNoise serves the compressed output from `staticfiles/`. Uploaded media goes to Cloudinary, since the serverless filesystem is ephemeral.

---

## Roadmap

- `coupons` is scaffolded but not yet implemented — discount codes are the next feature.
- Automated test suite; the app `tests.py` modules are still placeholders.
- Webhook-driven order status updates and delivery tracking.

---

## Related Repositories

| Repository | Description |
| --- | --- |
| [pzafira-client](https://github.com/AbirHasanPiash/pzafira-client) | React 18 + Vite storefront and admin console |
| **pzafira-cloth-store** | This service — Django REST API |

---

## Author

**[MD. ABIR HASAN PIASH](https://www.linkedin.com/in/a-h-piash/)**
[abirhasanpiash@gmail.com](mailto:abirhasanpiash@gmail.com) · [GitHub](https://github.com/AbirHasanPiash)

## License

Released under the [MIT License](LICENSE).
