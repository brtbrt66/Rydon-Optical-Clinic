# RHYDON repository

The manuscript-aligned Python/Django/MySQL application is in [django_backend](django_backend/README.md). The older TypeScript/D1 files below are an earlier working prototype retained for comparison; deploy the Django application for the manuscript architecture.

# Earlier TypeScript/D1 prototype

A private prototype for the four objectives in the revised RHYDON Chapters 1–3 paper. Use synthetic patient records until clinic authorization, privacy controls and clinical validation are complete.

## Objective coverage

| Paper objective | Implemented workflow |
| --- | --- |
| 1. Appointment scheduling | Customer catalog and available slots; customer booking, pending reschedule/cancellation and status history; staff confirmation, reschedule, visit progress and no-show; owner hours/capacity. Database capacity and status transitions are enforced. |
| 2. Customer and prescription records | Customer self profile and linked visit/order history; staff-assisted customer directory; a separate invited optometrist workspace for OD/OS sphere, cylinder, axis, PD and optional ADD, linked to a started or completed visit. Staff sees only RX references needed for order fulfillment, never the measurements. |
| 3. Inventory and decisions | Product variant and lens RX requirement; receipts, adjustments, on-hand/reserved/available ledger; owner-configured history coverage, lead time, safety stock and target coverage; deterministic 30-day released-sales rule evaluation with data-quality flags, saved input snapshot, rule version and owner accept/reject/override reason. The Django application now retrains a per-SKU smoothing model from 12 completed sales weeks and tracks holdout error. Gemini uses a pretrained model for trend classifications with owner corrections as context; the deterministic Python rule engine remains authoritative. |
| 4. Orders, sales and reports | Multi-item order header/lines, immutable line prices, partial payments, stock reservation, paid release, cancellation and saleable/unsaleable returns. Date-filtered released sales and stock movements, current stock snapshot, CSV sales export and customer order status. |

Customer entry: `/customer/login`; clinic team entry: `/operations/login`. Both use managed Sign in with ChatGPT identity. The owner is identified by the verified `RYDON_OWNER_EMAIL` server secret, and invites staff or optometrists by email. API permissions enforce the separate access paths.

## Stack and manuscript alignment

This implementation preserves the existing TypeScript/React/Vinext + Cloudflare D1 repository. The manuscript currently names Django/Python/MySQL. Update its implementation and architecture sections to match this prototype if this is the system you will present, or plan a separate migration before claiming the manuscript stack was implemented. Inventory recommendations are deterministic rule-based outputs; Gemini is an optional explanation layer, not an autonomous clinical or purchasing decision maker. It needs a server-side `GEMINI_API_KEY` and is subject to Google's available free-tier quota.

## Setup and limits

Run `npm ci`, `npx tsc --noEmit`, `npm run build`, and apply the ordered SQL migrations in `drizzle/` to D1. Hosted deployment needs the owner secret and D1 binding; do not commit secrets. The registered Site remains private/unpublished. The owner may load fictional sample records only into an empty catalog. Product prices and payments use integer Philippine pesos in this prototype; validate final clinic pricing before launch.

Before real clinic use, confirm licensed optometrist access, actual schedule and prices, patient privacy notice/consent and retention policy, backups and recovery, invoice/refund rules, historical sales quality, and the clinic's approved prescription workflow. A returned order changes the inventory disposition and reported sales state; it does **not** issue a refund or reconcile external payment providers. A staff-assisted customer profile does not grant an online account. Historical sales may need backfill and owner-approved coverage dates before the stock rule provides quantities. Reports show current order return status for orders released in the chosen date interval; they are not an as-of accounting ledger or profit report. No live patient data or public deployment was used here.
