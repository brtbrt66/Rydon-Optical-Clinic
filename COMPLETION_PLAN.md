# Rydon Optical Clinic — System Completion Plan

Updated: December 10, 2026 (Asia/Manila)

## How completion is tracked

- **Implemented:** code exists and the recorded checks passed; deployment or additional integration may remain.
- **Partial:** some code exists, with required work or verification outstanding.
- **To do:** implementation or verification remains.
- **Deferred:** intentionally postponed by the clinic.
- **Complete:** implementation, integration, required tests, and acceptance evidence are finished.

This baseline reflects source commit `4deeea63a3447383b8de8e4715ca1ce96984372a`. At that point 17 automated Django tests, browser input rule checks, and a local visual check of the login page had passed. These results cover specific cases; full system and production acceptance remain outstanding. No overall completion percentage is assigned.

## Completion chart

| ID | Priority | Work item | Current status | Completion / acceptance criteria |
| --- | --- | --- | --- | --- |
| 01 | P0 | Django hosting and MySQL | To do | Deploy Django with MySQL, apply migrations, serve static assets, configure durable image storage and HTTPS, and verify startup and health. The live link runs the actual application. |
| 02 | P0 | Customer and clinic authentication | Partial | Login, registration, logout and protected dashboards exist locally. Verify them on the deployed application; owner creates staff accounts; wrong-role and inactive accounts are denied. Customer login remains public and clinic login uses a separate direct URL. |
| 03 | P0 | Password recovery and account lifecycle | Partial | Reset flow exists. Configure SMTP, verify email delivery, expiry and single use, check password changes invalidate prior sessions/tokens as intended, and verify deactivation removes access. |
| 04 | P0 | Security hardening | Partial | RBAC, CSRF and validation exist. Complete the security checklist below, fix discovered issues, and retain test evidence. |
| 05 | P0 | Frontend and Django integration | Partial | Connect all approved screens to actual records; remove sample records from operational pages; preserve Rydon branding, teal layout and eyewear-only imagery. Provide loading, error and empty states. |
| 06 | P0 | Appointment booking | Implemented locally | Booking/history/walk-in screens and API are connected and covered by automated tests. Verify deployed flows, MySQL concurrency and clinic-approved duration; enforce the single branch's daily 8 AM–6 PM hours, approved durations, resource availability and conflict prevention. Support online and staff-created walk-in bookings. |
| 07 | P0 | Rescheduling and cancellation | Implemented locally | Customer request and staff review screens are connected and covered by automated tests. Deployed verification and clinic UAT remain. Keep the original slot until approval, recheck the new slot, release cancelled slots after approval, and show updated status to both parties. |
| 08 | P0 | Customer records and accounts | Implemented locally | Searchable records, editing, private notes, customer histories, activation and revocation screens/API are connected; deployment, browser/mobile review and UAT remain. restrict private notes and customer information by role; prevent account duplication and unauthorized password or role changes. |
| 09 | P0 | Products, photos and stock | Implemented locally | Owner product/category screens, uploads, drafts, archiving, staff stock screens and public catalog are connected. Production storage, MySQL verification and clinic UAT remain. Owner adds real products, photos, categories and prices. Staff can record permitted stock changes. Validate uploads, retain movement history, and verify availability updates after a sale. |
| 10 | P0 | Prescription workflow | Partial | API and access rules exist. Obtain the clinic-approved prescription fields, build the owner form, validate those fields, finalize after the eye exam, and expose finalized records read-only to authorized staff and the correct customer. |
| 11 | P0 | POS, orders and payments | Partial | API exists. Connect the POS and payment screens. Verify cash tendered/change, GCash reference recording, down payments, balance payments, price snapshots, stock deductions and transaction history. |
| 12 | P0 | Order status and customer account | Partial | Show Ordered → Preparing → Ready for Pickup → Released. Customer sees only their own orders, payments, balance and finalized prescriptions. Team views show the same persisted status. |
| 13 | P1 | Dashboards and reports | Partial | Basic queries and protected dashboard pages exist. Complete approved dashboard layouts, owner reports, date filters and totals, and reconcile every displayed figure with source records. |
| 14 | P1 | Inventory advice and data quality | Partial | Rule-based advice exists. Validate stock thresholds and sales counts against approved examples. Show actual data coverage, handle missing history honestly, and exclude supplier delivery-time calculations. |
| 15 | P1 | User-friendly interface | Partial | Complete the usability checklist below; verify desktop and mobile layouts and realistic customer, staff and owner task flows. |
| 16 | P0 | Full workflow and failure testing | To do | Test every role through the full application, including concurrent booking/sales, repeated submissions, invalid input, network errors and access denial. Resolve release-blocking defects and rerun affected tests. |
| 17 | P0 | Backups, recovery and operations | To do | Configure database/media backups, test restoration in an isolated environment, protect secrets, record deployment/migration steps, and configure error monitoring. |
| 18 | P0 | Clinic acceptance and handover | To do | Clinic staff and owner complete UAT with representative cases; record results, fix blocking issues, provide account/setup instructions and a short user guide, and obtain acceptance before live clinic use. |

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
- Gemini or trained ML is a separate decision. The implemented advice is rule-based. Any later ML work needs adequate authorized data, a defined target, and measured validation; missing historical records must not be invented.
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
