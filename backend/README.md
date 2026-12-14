# Rydon Django application

Frontend: HTML, CSS and JavaScript with Django templates. Backend: Python 3.12, Django 5.2 and Django REST Framework. Database: MySQL in deployment; SQLite is supported for isolated local development. Timezone: Asia/Manila. One branch, daily 8 AM–6 PM.

The connected modules include customer and clinic authentication, owner-managed staff accounts, customer records, appointments and change requests, configurable prescriptions, categories/products/variants/photos/stock, POS/payments/order tracking, favorites, clinic content and owner reports. No real patient records or product inventory are seeded.

## Local setup

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python manage.py migrate
python manage.py init_owner owner@example.com --first-name Clinic --last-name Owner
python manage.py runserver
```

On Windows use `.venv\Scripts\activate`. `init_owner` prompts privately for the sole owner/optometrist password; no default password is embedded. Local development uses console email. Production requires environment variables, MySQL, verified SMTP and persistent catalog-image storage. Do not commit a filled `.env`, databases, uploaded files, backups or clinical records.

## Browser routes

| Area | URL | Access |
| --- | --- | --- |
| Website, collection, product details | `/`, `/eyewear/`, `/eyewear/<id>/` | Public published catalog only |
| Guides/FAQs | `/help/`, `/help/<slug>/` | Published content only |
| Customer registration/login/recovery | `/register/`, `/login/`, `/forgot-password/` | Public |
| Clinic login | `/clinic/login/` | Direct URL; no public staff-login link |
| Customer account/profile/favorites | `/account/`, `/account/profile/`, `/account/favorites/` | Customer's own records |
| Change password | `/account/password/` | Signed-in account |
| Appointments and details | `/appointments/`, `/appointments/book/`, `/appointments/<id>/` | Customer's own or clinic team |
| Walk-in booking | `/clinic/appointments/walk-in/` | Staff/owner |
| Customer records and notes | `/clinic/customers/` | Staff/owner |
| Products and stock | `/clinic/products/` | Staff view/stock; owner manages catalog/prices |
| Categories, frame models and galleries | `/clinic/categories/`, `/clinic/frame-models/`, `/clinic/products/<id>/photos/` | Owner |
| Prescriptions and configuration | `/clinic/prescriptions/`, `/clinic/prescriptions/setup/` | Owner drafts/configures/finalizes; staff reads finalized |
| Sales and payment recording | `/clinic/sales/`, `/clinic/sales/new/`, `/clinic/sales/<id>/` | Staff/owner |
| Payment record print view | `/account/payments/<id>/record/` | Permitted team or the payment's customer |
| Staff accounts | `/clinic/staff/` | Owner only |
| Guides/FAQ editor | `/clinic/content/` | Owner only |
| Reports and CSV | `/clinic/reports/` | Owner only |

The customer profile links to its scoped order/payment and finalized prescription history. Browser access uses server sessions, CSRF protection and role checks; tokens are not stored by frontend pages. Password changes and account deactivation revoke previous access. Clinic login being hidden is a navigation preference, not the access-control mechanism.

## API routes

All start with `/api/`. Use `Authorization: Token <token>` over HTTPS. The API independently enforces role and record ownership.

| Area | Routes | Access |
| --- | --- | --- |
| Health | `health/` | Public DB health, no connection details |
| Accounts | `auth/customer/register/`, `auth/customer/login/`, `auth/team/login/`, `auth/password-reset/` | Public, rate-limited |
| Profile/password/logout | `auth/me/`, `auth/change-password/`, `auth/logout/` | Signed in |
| Staff | `staff/`, `staff/<id>/` | Owner |
| Customers | `customers/`, `customers/<id>/` | Team |
| Availability | `appointments/availability/` | Public, no patient data |
| Appointments | `appointments/`, `appointments/<id>/`, change/review subroutes | Own records/team; team reviews |
| Prescriptions | `prescriptions/`, `prescriptions/<id>/` | Owner writes; staff finalized; customer own finalized |
| Products/stock | `products/`, `products/<id>/`, `products/<id>/stock/` | Public published reads, owner catalog writes, team stock writes |
| Orders/payments | `orders/`, `orders/<id>/`, `orders/<id>/payments/` | Team writes, customer own reads |
| Dashboard/reports | `dashboard/`, `reports/`, `inventory/advice/` | Team dashboard, owner reports/advice |

## Operational rules

Appointments reserve a service resource. Reschedule requests retain the original slot until approval; approvals recheck availability. Cancellation frees a reservation only when approved. Customer overlaps across resources are prevented. The default 60-minute duration is provisional; obtain clinic approval before release.

The supplied blank prescription form provides the starting fields: date/company/patient/contact/age, OD and OS Sph/Cyl/Axis/Add, PD, lens type, frame and optometrist. The owner configures field types, limits and required rules and explicitly approves a version. Existing records retain their form version. Only a completed eye exam can receive a prescription; drafts remain owner-only and final records are locked and printable. Clinical values and numerical ranges are never guessed.

Each variant keeps its own SKU and stock. Public pages disclose availability, not exact quantities. POS retains sale-time unit prices and deducts stock transactionally. Prescription lenses are made to order after a finalized prescription. Signed browser sale reviews recheck the price; request keys prevent repeated sales/payments. Partial cash/GCash payments, tender/change, unique GCash references and balances are recorded. A GCash entry is a staff record, not a gateway verification. Status proceeds Ordered → Preparing → Ready for Pickup → Released, with full payment required before release.

Favorites and preferred frames attached to appointments do not reserve inventory. Only the owner publishes guides/FAQs; drafts remain private and content is escaped. Reports distinguish orders, payments received and selected orders' current balances using Manila date boundaries. Reorder advice uses thresholds and the last 30 days' observed units, not ML or supplier delivery time. Missing historical records are not invented.

Phone numbers, when supplied, are 11 ASCII digits starting with 09. Names allow punctuation, spaces and accents. Server validation checks email/passwords, required fields, lengths, quantities, exact money precision, appointment hours/conflicts and safe images. Photos must be JPEG/PNG/WebP, at most 5 MB. Uploads receive random filenames and only catalog image extensions are served. Use the owner forms to add actual products later.

## Verification

```bash
python manage.py collectstatic --noinput
python manage.py makemigrations --check --dry-run
python manage.py check
python manage.py test --noinput
node --test clinic/static/clinic/validation.test.cjs
```

The GitHub `Clinic verification` workflow uses MySQL 8.4, including four concurrent transaction scenarios. The December 14 run for commit `f6a75d4` passed all 102 tests, the isolated synthetic SQL restore, JavaScript checks, migration/static collection and production configuration checks. The resolved dependency scan covered 11 packages with no known advisories. Local SQLite passes 98 and skips those four MySQL races. Synthetic records only. Commit `54f94b3` additionally passed a Docker build and Gunicorn/MySQL HTTP probes before and after restart, including persisted media and unprivileged web processes. See the actual Actions result for later commits.

Deployment, verified SMTP, production image persistence/backups, full authenticated browser testing and clinic UAT remain separate release requirements. Follow [the release, backup and acceptance guide](../RELEASE.md) and [completion chart](../COMPLETION_PLAN.md). No production hosting or real clinic acceptance is implied by CI results.
