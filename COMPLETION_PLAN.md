# Rydon Optical Clinic — System Completion Plan

Updated: December 14, 2026 (Asia/Manila)

## How completion is tracked

- **Implemented:** code exists and the recorded checks passed; deployment or additional integration may remain.
- **Partial:** some code exists, with required work or verification outstanding.
- **To do:** implementation or verification remains.
- **Deferred:** intentionally postponed by the clinic.
- **Complete:** implementation, integration, required tests, and acceptance evidence are finished.

This baseline reflects source commit `4deeea63a3447383b8de8e4715ca1ce96984372a`. At that point 17 automated Django tests, browser input rule checks, and a local visual check of the login page had passed. These results cover specific cases; full system and production acceptance remain outstanding. No overall completion percentage is assigned.

## Completion chart

“Implemented” means the connected code and specified tests exist. Deployment and clinic acceptance are tracked separately; this is not a claim of live readiness.

| ID | Priority | Work item | Current status | Remaining acceptance work |
| --- | --- | --- | --- | --- |
| 01 | P0 | Django hosting, MySQL, durable images | Prepared | Approve additional hosting budget, provision a new Rydon project, configure environment/volumes and verify actual deployment. |
| 02 | P0 | Customer and separate clinic login, staff accounts | Implemented | Verify production login and proxy client-IP identity; initialize sole owner privately. |
| 03 | P0 | Password recovery and account lifecycle | Implemented; SMTP pending | Configure verified email delivery; verify deployed expiry, single-use and session revocation. |
| 04 | P0 | Security and validation | Implemented; release checks pending | Deployed HTTPS/cookies/headers, MySQL races and private clinic acceptance. |
| 05 | P0 | Frontend connected to Django | Implemented | Review every authenticated workflow and print view on staging and real devices. |
| 06 | P0 | Appointments and walk-ins | Implemented | MySQL races passed; production testing and clinic approval of the provisional 60-minute duration. |
| 07 | P0 | Reschedule/cancellation requests and review | Implemented | Deployed workflows and clinic acceptance; charges remain deferred. |
| 08 | P0 | Customer records, notes and account access | Implemented | Deployed access-denial checks and clinic acceptance. |
| 09 | P0 | Categories, products, variants, galleries and stock | Implemented | Owner enters actual products/prices; verify durable media, stock races and clinic acceptance. |
| 10 | P0 | Configurable prescriptions, versions and print | Implemented | Owner approves field/range configuration based on supplied blank form; clinical UAT and printing. |
| 11 | P0 | POS, partial cash/GCash payments and balances | Implemented | MySQL simultaneous sales/payment checks passed; deployed reconciliation and clinic acceptance. |
| 12 | P0 | Customer order and payment history/status | Implemented | Validate same persisted amounts/status across real deployed roles; full payment required before release. |
| 13 | P1 | Owner reports, date filters and CSV | Implemented | MySQL/Manila boundary checks and clinic reconciliation against authorized records. |
| 14 | P1 | Threshold advice and data coverage | Implemented | Owner configures stock thresholds; advice is rule-based, with no invented missing history or supplier lead time. |
| 15 | P1 | Usability and responsive layouts | Partial | Complete phone/tablet/desktop, keyboard, error recovery and actual clinic task review. |
| 16 | P0 | Full workflow, failure and concurrent tests | Partial | 98 local workflow/security tests passed; 4 MySQL races passed in CI; all 102 MySQL tests passed. Deployed failures still need checking. |
| 17 | P0 | Backups, recovery and monitoring | Prepared | Configure provider schedules/retention and error alerts; test isolated restore of database and media. |
| 18 | P0 | Clinic UAT and handover | Prepared | Execute the role/task checklist in RELEASE.md; record measured outcomes and obtain clinic acceptance. |
| 19 | P1 | Favorites and appointment preferences | Implemented | Confirm staff sees preferences without a stock reservation; clinic UAT. |
| 20 | P1 | Clinic guides, FAQs and policies | Implemented | Owner reviews and publishes actual clinic content; unpublished drafts stay private. |

**Priority:** P0 = required before live clinic use. P1 = required to complete the agreed system, following core operations.

## Security checklist

- [ ] Verify the permission matrix for anonymous, customer, staff and owner requests, including direct URL/API access.
- [ ] Verify that changing customer/order/appointment/prescription IDs cannot expose someone else's records.
- [ ] Confirm that only the owner can create staff, set product prices and finalize prescriptions.
- [ ] Add and test login and password-reset rate limiting with storage that works across production workers.
- [ ] Verify session expiry, logout, deactivation, password-reset token expiry and revocation of existing access.
- [ ] Enforce HTTPS, secure session cookies, CSRF protection and appropriate security headers in production.
- [ ] Keep credentials and service secrets in environment configuration; disable debug output in production.
- [ ] Validate all submitted fields on the server; test blank, null, oversized, malformed and unexpected values.
- [ ] Verify safe image uploads, permitted formats and size limits, and prevent uploaded files from executing.
- [ ] Test output escaping and common injection cases; keep private clinical details out of public responses and logs.
- [ ] Use database transactions and locking for booking, stock and payments; test races, duplicate references and repeated submissions on MySQL.
- [ ] Add sufficient audit history for account, prescription, stock and payment changes and verify who can access it.
- [ ] Review installed dependencies and fix applicable security findings before release.
- [ ] Protect backups and uploaded files, and verify a restoration without exposing real patient records.

## Functional acceptance scenarios

- [ ] A customer registers with valid information, signs in, signs out and resets a forgotten password.
- [ ] Entered mobile numbers accept exactly 11 ASCII digits beginning with 09; letters and excess digits are blocked in the form and rejected by the API. The optional phone field can remain blank.
- [ ] Emails and passwords are validated; password confirmation must match. Names allow legitimate spaces, punctuation and accented letters.
- [ ] Appointment dates, times, required fields, quantities, prices, cash amounts and reference lengths show useful validation errors.
- [ ] Two customers cannot reserve overlapping appointments for the same clinic resource.
- [ ] Reschedule approval rechecks availability and does not lose the original slot on failure.
- [ ] Cancellation frees availability only after the team approves it.
- [ ] Staff can manage permitted customer and appointment records without gaining owner access.
- [ ] Prescription lenses cannot be ordered before the required finalized eye-exam prescription exists.
- [ ] A sale reduces stock exactly once; a failed sale leaves the order and stock consistent.
- [ ] Cash and GCash payments update paid and remaining balances correctly; overpayment and duplicate GCash references are rejected.
- [ ] Customer screens and clinic screens display the same persisted status and amounts.
- [ ] Empty databases, missing images, no available slots and unavailable email services produce understandable states.
- [ ] Reports reconcile with sales, payment and stock records for the selected dates.

## User-friendly interface checklist

- [ ] Preserve the approved Rydon logo, teal/cream styling and eyewear-only hero imagery.
- [ ] Provide readable labels, adequate contrast, visible keyboard focus and usable touch targets.
- [ ] Test phone, tablet and desktop layouts without horizontal page overflow.
- [ ] Put errors beside the relevant field and preserve valid input after a rejected submission.
- [ ] Explain required fields and supported formats before submission.
- [ ] Provide password visibility controls without revealing passwords by default.
- [ ] Disable duplicate submissions while a request is processing and show the result clearly.
- [ ] Use clear status labels and confirmation prompts for consequential record changes.
- [ ] Provide search/filter tools where lists become long; use sensible loading and empty states.
- [ ] Ask actual clinic users to complete representative tasks and record any confusion or assistance needed.

## Dependencies and deferred decisions

- Clinic-approved appointment durations and prescription form fields must be settled before those workflows are accepted.
- The owner will enter actual products and prices. Preview products are illustrative only.
- Service charges, rescheduling/cancellation charges and additional dashboard features were deferred.
- Email notifications beyond password recovery remain deferred; in-app status must still work.
- Gemini ranking is optional and owner-initiated. Verify the live model with authorized product totals before clinic use. Never invent missing sales history.
- The raw clinic sales workbook and personally identifiable clinical records must stay out of the public repository.

## Recommended working order

1. Finish authentication deployment and the P0 security foundations.
2. Connect appointment booking and change-request screens.
3. Connect customer records, products, stock and prescription forms.
4. Connect POS, payment recording and order tracking.
5. Finish reports, inventory advice and mobile/usability refinements.
6. Complete MySQL integration tests, recovery testing, clinic UAT and handover.

## Release gate

Approve the system for live clinic use only when all P0 items are complete, the agreed P1 functions are accepted, and no unresolved defect compromises access control, customer privacy, financial totals, stock consistency or appointment availability. Retain dated test results and the exact source version. Continue monitoring and correcting issues after deployment; passing tests is evidence for the tested scenarios, not a promise that software can never fail.

## Verification record

| Version/date | Verification | Result |
| --- | --- | --- |
| Source 4deeea6, December 10, 2026 | Django automated workflow, validation and authentication suite | 17 tests passed locally using synthetic data |
| Source 4deeea6, December 10, 2026 | Browser input-rule checks | Passed locally |
| Source 4deeea6, December 10, 2026 | Customer login visual inspection | Checked in local browser |
| Pending | Production MySQL and concurrency checks | Not yet verified |
| Pending | Production email, HTTPS and full browser workflows | Not yet verified |
| Pending | Clinic UAT and backup restoration | Not yet verified |


## Appointment module update — December 10, 2026

Customer booking, live time choices, appointment history/details, reschedule/cancellation requests, clinic search/filtering, walk-in registration, review decisions and status updates are implemented. Both roles read the same stored records. Customer ownership, role restrictions, CSRF, invalid inputs, original-slot preservation, conflicting approvals and transactional walk-in rollback are covered by tests.

Verification: **30 Django tests passed** on local SQLite using synthetic records; Django system checks, migration consistency, JavaScript syntax and browser input-rule checks passed. The public booking entry and a rendered booking layout were visually reviewed. This does not establish production readiness: authenticated full-browser workflows, mobile UAT, MySQL race tests, SMTP, deployment and clinic acceptance remain outstanding. Appointment duration is still a provisional 60 minutes. No charges were introduced.

## Customer module update — December 14, 2026

Customer search/filtering, paginated records, permitted profile editing, private clinic notes, appointment/prescription/order/payment histories, record activity, and account activation/deactivation are implemented. Customer data is scoped by role and ownership. Both API and browser writes use the same validation and audit rules. Deactivation revokes API tokens and old sessions even after reactivation, while retaining clinic records and appointments.

Verification: **41 Django tests passed** locally on SQLite using synthetic records. Django system checks, migration consistency and browser input-rule checks passed. New customer browser/mobile visual review, MySQL race tests, deployment, SMTP delivery and clinic acceptance remain outstanding. Migration `0005` is required; the changed session hash signs existing browser sessions out on rollout. Products and inventory screens are next.

## Product Management update — December 14, 2026

Owner/Admin (the existing owner/optometrist role) can create/edit categories and their images/display order, create/edit products with photos/SKUs/prices, save drafts, publish and archive/restore records. Staff can view inventory and record stock receipts/adjustments, with movement history identifying the actor. Public catalog and API expose published active products under active categories and show availability without exact quantities. Archived records remain linked to past sales.

Custom categories are independent from the product type used to enforce prescription-lens rules. Prescription lenses remain made to order after a finalized eye-exam prescription. No real products were seeded. Migrations 0006–0007 add catalog structure and map existing product types into four default editable categories. Apply migrations before rollout; duplicate SKUs differing only by case must be reconciled before the new uniqueness constraint is applied.

Verification: **55 Django tests passed** locally on SQLite with synthetic data, plus system/migration checks and browser input-rule checks. Migrations applied successfully to a fresh local database. Rendered desktop product/editor layouts and a 390-pixel product layout were visually checked; authenticated full-browser workflows, real-device testing, MySQL race tests, production image storage/backup and clinic UAT remain outstanding.

## Remaining sequence authorized — December 14, 2026

The user authorized continuation through the remaining modules: prescription management; variants/details; product pages/filters; POS/payments/order tracking; favorites tied to appointments; clinic guides/FAQs; reports; deployment and acceptance preparation. Prescription fields are configurable. The supplied blank prescription form is the starting layout. Human clinical approval/UAT and production verification cannot be inferred from automated tests.

### Prescription milestone

Owner configuration, form versions, draft/review/finalization, finalized record locking, print views and role/ownership checks are implemented. 70 Django tests passed locally (15 prescription tests). Migration 0008 adds form versions and revision checks. Clinical limits and required fields are configured by the optometrist; no patient values or unconfirmed medical ranges were seeded. Browser printing, clinical acceptance and production MySQL concurrency remain outstanding.

## Remaining-module implementation — December 14, 2026

Product variants/details and galleries, public filters and product pages, signed-review POS with duplicate-submission protection, partial payments and pickup tracking, favorites/appointment preferences, owner-approved guides/FAQs, date-filtered reports/CSV and owner staff-account controls are connected. Database-backed login/recovery/registration counters work across workers. Password changes and deactivation revoke previous access. Production Docker/Gunicorn/WhiteNoise configuration and a database-aware health endpoint are prepared. Migrations 0009–0012 are required after the prescription milestone.

Local verification: 102 tests discovered, 98 passed and 4 MySQL-only races skipped on SQLite. Static collection, migration consistency and production configuration checks passed. A direct dependency scan reported no known advisories after updating Pillow to 13.0.0. GitHub Actions will run MySQL 8.4 workflow and concurrent transaction checks; consult the actual run before claiming them passed. Production hosting, verified SMTP, provider backups/restoration and clinic UAT remain pending. See RELEASE.md for exact setup, limitations and acceptance tasks.

### Verified MySQL and recovery milestone

Commit `f6a75d4`: all 102 MySQL 8.4 tests passed, including the four transaction races; JavaScript, static collection, migrations and production settings passed. The disposable SQL backup/restore drill verified appointment/prescription/form versions, sale-time prices, payment/change/balance, stock and notes. Full resolved dependency scan: 11 packages, no known advisories. Browser review covered public filters/help, rendered prescription/POS and narrow prescription/report layouts, with no document overflow in those measured previews. Live deployment, SMTP, actual provider backup schedules/restoration, authenticated browser workflows and clinic UAT remain pending.

### Production-container verification

Commit `54f94b3` passed Docker build, real Gunicorn startup and restart with MySQL, unprivileged web processes, HTTP-to-HTTPS redirects, the private report login gate, static assets and persisted catalog image checks. All 102 MySQL tests and the synthetic SQL restore also passed in that run. This is isolated integration evidence, not a live deployment. Paid Rydon hosting remains unprovisioned pending the user's decision. SMTP, owner initialization and clinic acceptance remain required.

## Inventory and acceptance milestone

Apply migration 0013. Explicit customer stock reservations, local and Gemini-assisted review, duration approval, opening CSV preview and the clinic acceptance log are implemented. Follow [RELEASE.md](RELEASE.md) for the remaining live checks. Synthetic automated tests cannot establish clinic acceptance.
