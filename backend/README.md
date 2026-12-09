# Rydon Optical Clinic Django backend

The first backend phase provides JSON APIs for customer accounts, staff and owner access, appointments, prescriptions, products, inventory, POS orders, payments, and reports. It contains no clinic customer records, sales spreadsheet, real products, passwords, or API keys. The static frontend preview in the repository is a separate design demonstration; it is **not yet connected** to these APIs.

## Stack

Python 3.12, Django 5.2, Django REST Framework, MySQL for deployment, and SQLite for isolated local development and tests. Manila timezone; one clinic branch open daily from 8 AM to 6 PM.

## Local setup

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python manage.py migrate
python manage.py init_owner owner@example.com --first-name Clinic --last-name Owner
python manage.py runserver
```

On Windows use `.venv\Scripts\activate` instead of `source .venv/bin/activate`. `init_owner` asks for a password without storing it in the repository. For deployment, set the values in `.env.example` as environment variables and use MySQL. Never commit a filled `.env`. Configure working SMTP settings before using password reset. Product image uploads need durable private-origin storage and backup planning in deployment.

## API routes

All routes start with `/api/`. Token requests use `Authorization: Token <token>` over HTTPS. Customer and team login are separate; the team login URL is not shown in the public frontend. This is a navigation choice; server permissions still enforce every access rule.

| Area | Routes | Access |
| --- | --- | --- |
| Accounts | `auth/customer/register/`, `auth/customer/login/`, `auth/team/login/`, `auth/password-reset/` | Public |
| Accounts | `auth/me/`, `auth/logout/`, `auth/change-password/` | Signed in |
| Staff | `staff/`, `staff/<id>/` | Owner only |
| Customer records | `customers/`, `customers/<id>/` | Staff/owner |
| Booking | `appointments/availability/` | Public |
| Appointments | `appointments/`, `appointments/<id>/`, `appointments/changes/`, `appointments/<id>/changes/`, `appointments/changes/<id>/review/` | Scoped by role; review by team |
| Prescriptions | `prescriptions/`, `prescriptions/<id>/` | Owner writes; staff reads finalized; customer reads own finalized |
| Catalog | `products/`, `products/<id>/` | Public reads; owner writes |
| Stock | `products/<id>/stock/` | Staff/owner |
| Orders | `orders/`, `orders/<id>/`, `orders/<id>/payments/` | Team writes; customer reads own |
| Overview | `dashboard/` | Staff/owner |
| Reports | `reports/`, `inventory/advice/` | Owner only |

Appointments are initially pending and reserve a service resource. Eye examinations and contact lens consultations use the optometrist resource; frame fitting uses the staff resource. The default 60 minute duration is provisional and can be changed with `RYDON_SLOT_MINUTES`; all bookings in a running instance use the same setting. A reschedule request preserves its original reservation until approval, when availability is checked again. A cancellation request frees the slot only on approval. Staff can also create walk-in bookings.

Prescription details are a draft JSON object until the clinic approves its exact form fields. Only the owner/optometrist can finalize a prescription after a completed eye exam; finalized entries are locked. Prescription lenses require a finalized prescription and are treated as available to order rather than shelf stock.

Owner creates products and prices. Staff and owner record stock receipts/adjustments. POS orders subtract stocked products atomically, retain sale-time prices, and can receive multiple cash or GCash payments. Cash records tendered and change; GCash records a unique reference. Status flows Ordered → Preparing → Ready for Pickup → Released. Customers can read only their own orders and balances.

Inventory advice currently applies transparent reorder rules and 30-day sales counts. It does not use supplier delivery time or claim a trained machine-learning model. Gemini is not called; any future integration must exclude personal and prescription data and be authorized by the clinic.

## Verification

```bash
python manage.py check
python manage.py test clinic
```

The automated tests use synthetic records. Production readiness still needs a MySQL environment, HTTPS, configured email, durable image storage, backups, proper rate limiting, and integration with the customer/team frontend. Do not import the real sales workbook into a public repository.
