# Rydon Optical Clinic Django backend

The first backend phase provides JSON APIs for customer accounts, staff and owner access, appointments, prescriptions, products, inventory, POS orders, payments, and reports. It contains no clinic customer records, sales spreadsheet, real products, passwords, or API keys. The Django application now includes functional customer registration, customer and team login, password reset, logout, protected dashboard pages, and appointment booking and management screens. The static preview in the repository root remains a separate design demonstration; the remaining operation screens still need frontend integration.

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


## Browser pages and input validation

Run the Django application to use `/login/`, `/register/`, `/clinic/login/`, `/forgot-password/`, `/account/`, and `/clinic/`. Clinic login is a direct URL only, with no link in public navigation. Browser accounts use Django sessions and CSRF protection; browser pages do not store API tokens. Customers, staff, and the owner are redirected to the correct dashboard. Only the owner can create staff accounts through the existing API. Password reset emails require SMTP configuration; development uses console email.

Entered mobile numbers must be exactly 11 ASCII digits beginning with `09`; the optional phone field may remain blank. The registration form blocks letters and input beyond 11 digits. Both browser and API submissions are checked. Names allow spaces, punctuation and accented letters; no unnecessary letters-only rule is imposed.

Email addresses, password strength and confirmation, required text fields, maximum text lengths, whole-number quantities, positive monetary values with two decimal places, stock limits, product photos, appointment times, and payment details are validated. Invalid updates are rejected before data is saved. Product photos must be JPEG, PNG or WebP and at most 5 MB. Target stock must meet the minimum. Payment references have a length limit; no invented GCash reference format is imposed. Prescription-specific numeric ranges remain deferred until the clinic approves its form.

`clinic/static/clinic/validation.js` also provides reusable browser restrictions for the future POS/product forms. It is loaded on the Django pages; call `RydonValidation.init(container)` after adding dynamic form controls. Only fields with designated names or `data-validate` attributes receive numeric restrictions. Django always checks submitted values independently.

Verification: 30 Django tests passed, covering workflows, invalid inputs, login roles, customer isolation, CSRF, registration, and password reset. `node clinic/static/clinic/validation.test.cjs` checks phone and numeric input rules. Login layout was inspected in the local browser. Production MySQL, SMTP delivery and deployed browser flows remain to be verified.


## Appointment screens

- `/appointments/`: customer history or clinic list with date/status filters, customer search for the team, pagination and a pending-request queue.
- `/appointments/book/`: service/date/time selection, live availability, a refresh fallback without JavaScript, and server validation.
- `/appointments/<id>/`: booking details, status, change-request history, and permitted actions.
- `/appointments/<id>/reschedule/` and `/appointments/<id>/cancel/`: requests requiring clinic review. The original booking stays reserved until approval.
- `/clinic/appointments/walk-in/`: staff/owner booking for an existing customer or a new customer record. New records receive an undisclosed random password; customers can use the existing password-reset flow once clinic email is configured.
- Team actions confirm bookings, check in, complete visits, cancel appointments and approve/decline requests. Checking in or cancelling also closes stale pending change requests.

A customer cannot reserve overlapping services even when the services use different resources. Creation and reschedule approval recheck availability inside transactions. Customer access is restricted to their own records; mutations use POST with CSRF protection. Availability responses contain times, not patient information.

The 30-test suite includes booking/history, duplicate submissions, ownership, role denial, invalid times, cross-resource customer conflicts, reschedule conflict rechecking, cancellation/rejection, status transitions, new/existing walk-ins with rollback, filters, escaping, CSRF and anonymous redirects. A rendered booking layout and public booking entry were inspected in the local browser. Authenticated end-to-end browser interaction and MySQL concurrency still need verification before release. The default 60-minute duration remains provisional pending clinic confirmation.


## Customer records and accounts

Implemented December 14, 2026 (Asia/Manila):

- `/clinic/customers/`: staff/owner customer search by name, email or phone, account-state filter and pagination.
- `/clinic/customers/add/`, `/clinic/customers/<id>/`, `/clinic/customers/<id>/edit/`: create, review and update customer records, private clinic notes and account activation/deactivation.
- `/account/profile/`, `/account/profile/edit/`: customer profile, permitted name/phone updates and own appointment, finalized-prescription, order and payment histories.
- `/account/orders/<id>/` and `/account/prescriptions/<id>/`: scoped read-only records. Staff/owner can read finalized prescriptions; draft prescription fields remain in the separate prescription workflow.

The browser and API share validated customer writes. Customers cannot set roles, status, clinic notes or login email through their profile. Login-email changes require a future verified change process. New clinic-created accounts receive an undisclosed random password; password recovery requires working SMTP. No email is automatically sent by these screens.

Account deactivation retains clinic records and appointments, deletes API tokens, and increments a session version so old sessions remain invalid after reactivation. Migration `0005` adds the session version and audit field names; run `python manage.py migrate` before serving the updated application. This session-hash change signs existing browser sessions out once during rollout. Audit events identify the actor, time and changed field names without copying private field values.

Verification: 41 Django tests passed locally using SQLite and synthetic data. System and migration checks and browser input-rule tests passed. The new customer layouts have not received browser/mobile visual verification in this run. Production MySQL, SMTP, deployment and clinic UAT remain outstanding.


## Product Management and inventory

Implemented December 14, 2026:

- `/clinic/products/`: Owner/Admin product management or staff inventory, with category/status/search filters and pagination.
- `/clinic/products/add/` and `/clinic/products/<id>/edit/`: owner-only product photos, category, clinical product type, price, draft/publish controls and thresholds. Opening stock is recorded as a receipt. Subsequent quantity changes use stock movements.
- `/clinic/categories/`, `/clinic/categories/add/`, `/clinic/categories/<id>/edit/`: owner-only categories, photos, names and display order. Add a category in a separate tab and refresh choices without clearing product details.
- Product/category state actions archive and restore with POST and CSRF protection. Category archiving hides its products and prevents new sales/stock edits until restoration. Previous sale links and prices remain intact.
- `/clinic/products/<id>/stock/`: staff/owner stock receipts/adjustments and paginated movement history. Negative stock, negative receipts and manual sales entries are rejected. Sales movements come from POS.
- `/eyewear/`: public/customer catalog with categories, photos, prices, search and availability. Draft and archived products are hidden. Exact stock quantities have been removed from public product API responses.

`catalog_category` is the editable category relationship. Existing `category` is retained as the clinical product type for API compatibility and prescription validation. A custom category cannot bypass the finalized-eye-exam rule. Prescription lenses have no shelf quantity/thresholds. Product type is locked when stock or sales exist. New browser products default to draft; existing API clients retain the previous publish default unless they submit `published: false`.

Run migrations 0006 and 0007 before rollout. They add published/category fields, safe image paths, case-insensitive SKU uniqueness, and four editable default categories with existing products assigned. Reconcile any existing duplicate SKUs differing only by case before migration. No actual products or clinic records are seeded. Older code-created products without a category remain readable for compatibility; the management form requires an active category when adding/editing.

Images must be verified JPEG, PNG or WebP and no larger than 5 MB; generated storage filenames avoid unsafe extensions. Replaced/removed images are no longer referenced; old files are retained in storage pending an operational retention/cleanup policy. Configure durable storage, backups and media serving before production.

Verification: 55 Django tests passed, including role/URL/API checks, CSRF, drafts, availability privacy, image validation, categories, duplicates, archival history, stock rules and prescription requirements. System/migration checks, a fresh local migration run, JavaScript syntax and input-rule checks passed. Desktop product/editor and 390-pixel product layouts were inspected using rendered synthetic previews. Full authenticated browser, real-device, production MySQL/concurrency and clinic acceptance checks remain pending.


## Configurable prescription workflow

The owner/optometrist configures a versioned form at `/clinic/prescriptions/setup/`. Starting labels follow the blank clinic form supplied on December 14, 2026: date, company, patient, contact number, age, OD/OS Sph/Cyl/Axis/Add, PD, lens type, frame and optometrist. The owner confirms the actual required fields and any clinical limits. No clinical ranges or prescription values are invented or prefilled.

`/clinic/prescriptions/` lists owner drafts/finalized records and completed eye exams awaiting entry; staff sees finalized records only. Draft entry is available from completed eye-exam details. Save, review and explicitly finalize; finalized records are locked and can be printed by authorized staff and the correct customer. Customer views remain under `/account/profile/` and `/account/prescriptions/<id>/`.

Migration 0008 adds prescription form versions and draft revisions. Apply it before rollout. Existing finalized records remain readable and locked. New writes through the API require an approved form; use its field keys, `template_id`, and the current `revision` when updating an existing draft. Unknown keys, invalid configured values, stale drafts and duplicate finalizations are rejected. Form changes create new versions and do not alter prior prescriptions. The completed appointment is locked during creation to serialize competing writes. Audit events record draft/finalization actions without copying clinical values.

Verification: 70 local Django tests passed, including 15 new prescription tests, with synthetic data and SQLite. The form configuration supports text, long text, date, phone, integer, decimal and dropdown fields. Clinical acceptance, browser/print verification and MySQL concurrency remain required before real clinic use.
