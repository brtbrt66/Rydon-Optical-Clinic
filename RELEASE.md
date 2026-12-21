# Rydon release and clinic acceptance

Prepared December 14, 2026, Asia/Manila. This describes implemented code and remaining operational work; it is not a clinical acceptance certificate.

## Implemented modules

| Role | Main functions |
| --- | --- |
| Customer | Register/login/reset password; own profile, appointments, reschedule/cancellation requests, finalized prescriptions, orders, payments, balances, favorites; public product availability and guides |
| Clinic staff | Customer records/private clinic notes, appointments and requests, finalized prescription reading, stock receipts/adjustments, POS, partial cash/GCash payments, order preparation/pickup/release |
| Owner/optometrist | All staff functions, staff account creation/deactivation, categories/products/photos/variants/prices, configurable prescription forms and finalization, guide/FAQ publication, reports/CSV and stock advice |

Public login is `/login/`; the separate clinic portal is `/clinic/login/` with no public login link. URL obscurity does not grant access: all clinic views independently enforce roles. The owner is the optometrist; no fourth administrative role was added.

Prescription setup starts from the supplied blank clinic form. The owner approves a version and configures required fields, types and numerical limits before use. Drafts are private to the owner; final records are immutable and remain tied to their original form version. Staff and customers cannot finalize prescriptions. Clinical ranges have not been guessed.

Each color/size variant has its own SKU and shelf balance. Favorites and appointment preferences do not reserve stock. Prescription lenses are made to order only after a finalized eye-exam prescription. POS review uses current server prices; recorded prices and payment amounts persist. Cash change and partial balances are supported. GCash entries record a reference after staff verifies the payment; they do not initiate or verify an electronic transfer. Orders must be fully paid before release.

Reports distinguish order value, payments received within the date range, and current outstanding balance on orders created in the range. Stock advice uses configured thresholds and observed units sold in the last 30 days, not ML or supplier lead time. Missing historical records are not filled with invented data.

## Deployment configuration

Use the confirmed repository `brtbrt66/Rydon-Optical-Clinic`, branch `main`, service root `/backend`, its Dockerfile and configuration file `/backend/railway.toml`. `start.sh` requires production settings, applies migrations and starts Gunicorn. `serve.py` prepares the media mount and drops the server to UID/GID 10001 before serving requests. WhiteNoise serves collected static assets. `/api/health/` checks database connectivity and returns HTTP 503 without connection details when unavailable. Do not expose the site to patients before the release checks below pass.

1. Provision a **new Rydon project**, a MySQL database and one web service. Do not reuse or modify the unrelated connected projects. Hosting consumes paid resources; agree the additional hosting budget before provisioning them.
2. Set `DJANGO_DEBUG=0`, a strong generated `DJANGO_SECRET_KEY`, `DB_ENGINE=mysql`, and the database connection variables in `backend/.env.example`. Use provider variable references for credentials, never literal secrets in GitHub. Use a least-privilege application database account and keep the database off public networking when possible.
3. Attach durable storage to the web service at `/data` and set `MEDIA_ROOT=/data/media`. This directory serves **public catalog images only**. Do not upload prescriptions, patient documents or database backups there. The media route permits only image extensions and rejects path traversal. Volumes require a single web replica; plan object storage before horizontal scaling.
4. Set the public hostname and trusted HTTPS origin. The Railway healthcheck host is allowed when a Railway public domain is configured; only `/api/health/` is exempt from HTTPS redirection so the platform can perform internal HTTP readiness probes. `RAILWAY_PUBLIC_DOMAIN` is automatically added to allowed hosts and CSRF origins. Set `DJANGO_SECURE_PROXY_SSL_HEADER=1` only behind the provider's trusted HTTPS proxy. Keep HSTS include-subdomains/preload off unless all domain subdomains are controlled and HTTPS-only. Their two Django deployment warnings are expected under that deliberate policy.
5. Set SMTP host, port, TLS, account credentials and a verified `DEFAULT_FROM_EMAIL` in the provider's secret settings. Never paste credentials into chat. Test actual delivery, reset expiry and one-time use; console email is development-only. Do not enable password recovery for clinic use before delivery is verified.
6. Initialize the sole owner using `python manage.py init_owner <owner-email>` in a private interactive service console. The user enters the password privately. No default owner password exists. Create staff accounts from `/clinic/staff/` and communicate individual passwords privately; each user can change their own password.
7. Configure the clinic-approved appointment duration. The current 60-minute setting is provisional; `RYDON_SLOT_MINUTES` applies until the owner approves a duration in `/clinic/setup/`. Hours are daily 8 AM–6 PM, Manila. Apply migrations, approve the prescription template, and enter real products/prices through the owner UI.
8. Verify HTTPS, secure cookies, role access, image persistence after restart, database health, startup logs and the actual deployment's commit. Monitor failed health checks and application errors without logging clinical details or passwords. Review dependencies and install security fixes routinely.

Authentication limits use database counters shared across workers. The default identity is server `REMOTE_ADDR`. Behind a proxy, set `AUTH_TRUSTED_CLIENT_IP_META` only to a client-IP header the proxy reliably overwrites; otherwise all visitors may share the proxy's quota. Do not trust client-supplied forwarding headers. Login: 50 attempts/15 minutes; registration: 10/hour; recovery: 5/hour per identity. Limits are fixed windows. Schedule `python manage.py cleanup_auth_windows` daily; startup also removes counters older than two days.

## Backup and recovery procedure

Before first clinical use, enable daily backups of both MySQL data and the media volume, confirm provider retention and restore eligibility, and keep encrypted off-provider copies under clinic control. Backups contain personal/clinical data: restrict access, do not place them in this public repository or public media directory, and never share them through screenshots or chat. Record each backup's date, source commit, schema migration version, checksum and custodian. The clinic must approve retention and recovery objectives.

For a consistent MySQL logical backup use a provider-supported backup or a compatible `mysqldump --single-transaction --quick --routines --triggers --no-tablespaces` through a protected credential file. Do not type passwords into command arguments or shell history. Back up media separately. If database and media cannot be captured together, pause owner catalog edits while taking their pair. Do not change official managed-database internals to implement a backup.

Perform the restore drill in a separate disposable environment with outbound email disabled, never over the live database:

1. Restore the database backup and matching media copy; point the restored application at that environment only.
2. Verify schema migration state, database health, expected record counts and image checksums.
3. With authorized test accounts, check a prior appointment, finalized prescription, order item prices, payment ledger, balance and stock movement reconciliation. Keep the evidence private.
4. Record elapsed recovery time and backup age. Obtain clinic acceptance of the recovery result. Remove the disposable environment and its sensitive copies under the approved retention policy.

Provider schedules, actual production backups and restoration are **not configured or verified by this code commit**. The CI database is disposable synthetic data; its results do not certify recovery of clinic records.

## Verification and acceptance record

MySQL 8.4 verification passed all **102 tests**, including simultaneous last-unit sales, repeated submissions, overlapping bookings and overpayment prevention. The isolated SQL backup/restore fixture passed for commit `f6a75d4`; it verified appointments, prescription/form version, historical prices, payments/change/balance, stock movement and private notes using synthetic data only. [Verification run](https://github.com/brtbrt66/Rydon-Optical-Clinic/actions/runs/49217741780). Local SQLite passes 98 and skips the four MySQL-only races. Static collection, migration consistency, production configuration checks (with explicit HSTS policy) and JavaScript checks passed. The full resolved dependency scan checked 11 packages and reported no known advisories after updating Pillow to 13.0.0. Commit `54f94b3` also passed the Docker build and live Gunicorn probes before and after restart: database health, unprivileged UID 10001, HTTPS redirects, unauthenticated denial of private reports, static logo and a catalog image on persistent storage. [Container and full verification run](https://github.com/brtbrt66/Rydon-Optical-Clinic/actions/runs/49218293990). These were isolated CI containers; no paid Railway resources were created.

Clinic UAT remains unperformed. Have the customer, staff and owner complete these tasks on a private staging system with synthetic records first. Record date, evaluator, commit, expected/observed result, pass/fail and defects; retest fixes.

| Task | Expected result |
| --- | --- |
| Register, wrong-role login, password change/reset, inactive account | Valid account succeeds in its portal; invalid roles/credentials fail; old access is revoked; recovery email works |
| Book, reschedule and cancel; two customers choose one slot | Hours/conflicts enforced, original slot retained pending review, only one reservation wins |
| Access another customer's URLs/API IDs | Denied without leaking private notes, orders, payments or prescriptions |
| Configure prescription, save draft, finalize completed eye exam | Labels match clinic form, required rules applied, draft private, final immutable and printable for permitted users |
| Add categories, frame variants and photos; receive/adjust stock | SKU/price/quantity/photo checks apply; per-variant balances and movement history agree |
| Sell last frame twice, submit sale/payment twice | One valid stock deduction/payment; conflicting request rejected with understandable feedback |
| Part cash payment, verified GCash balance payment, order pickup | Exact tender/change/balance; unique reference; customer sees matching record; release requires full payment |
| Save favorites, book with preferences, publish an approved FAQ | Preferences visible to staff without stock reservation; drafts private; no unsafe HTML executes |
| Report over month/day boundary and export | Manila dates and ledger totals reconcile; no invented historical records; CSV omits patient details |
| Phone/tablet/desktop and keyboard-only tasks | Labels, errors, focus, navigation, touch targets and print layouts usable without assistance |
| Restart service; database outage; isolated backup restore | Images persist; health reports failure safely; approved recovery objective is met |

Charges, future dashboard additions, email notifications beyond recovery, custom model training, virtual try-on, quiz and loyalty remain deferred. Do not claim the system is flawless or accepted before measured deployment and clinic evidence exists.

Rendered POS and prescription layouts and 390-pixel embedded prescription/report layouts were reviewed in the browser. The latter had no horizontal document overflow (375 CSS pixels available after scrollbar); the mobile clinic menu collapsed and expanded correctly. Public catalog invalid-price feedback and help pages were checked interactively. These are layout/public-interaction checks, not authenticated full-browser acceptance or real-device UAT.

## Inventory and clinic setup (migration 0013)

1. Apply migrations. Run the interactive owner command once in a private service console. Newly initialized owners have clinic permissions without the Django superuser flag. Existing accounts are unchanged.
2. Sign in through `/clinic/login/` and open **Clinic setup**. Approve appointment minutes and review all prescription fields and limits with the optometrist. Existing bookings retain their end time. Reschedules use the current duration.
3. Enter products manually or use **Import opening stock**. Download the UTF-8 CSV template, enter actual verified balances, preview and confirm within 15 minutes. Keep the default category names active for imports. Each SKU is new and unpublished. Corrections use stock adjustments. A target of zero excludes a product from ranked reviews.
4. Under Products choose **Reserve stock**. Staff or owner holds remain until consumed or explicitly released. Review active holds daily, including after cancellations and account changes. A sale consumes the buyer’s oldest holds before free stock, with one physical deduction at sale time. Favorites and appointments create no hold.
5. In **Inventory review**, run local checks first. Set `GEMINI_API_KEY` privately on the server and optionally set `GEMINI_MODEL` to a supported structured-output model. Restart the app. Only an explicit owner request sends a batch of up to 25 flags to Google. Send no patient fields, identifiers, free text, prices or credentials as prompt data. Review the configured provider's data handling and billing before using real inventory. Verify the displayed source, an excess and low-stock flag, and a provider outage with synthetic SKUs first. Local rules compute all quantities. Gemini ranks flags and selects evidence codes. Explanations use verified local numbers. This does not train a model. Changed inputs invalidate decisions. Accept, dismiss and override only record decisions.
6. Use **Clinic setup → Clinic acceptance tests** with real clinic participants. Use synthetic records and record the tested commit, results and issues without patient data. Retest after fixes. A local automated pass never writes a live acceptance result.

### Encrypted off-provider backup

Run `bash ops/backup.sh` daily on a trusted Linux backup host with GNU utilities, compatible MySQL clients, gzip, tar and GnuPG. Configure a private read-only catalog mount and a restricted MySQL client option file with authenticated transport. Set `MYSQL_OPTIONS` to its absolute path, `DB_NAME` to the schema, `MEDIA_ROOT` to the catalog mount, `BACKUP_ROOT` to a private directory outside source and media, `BUILD_SHA` to the deployed commit and `RECIPIENT` to the independently verified full fingerprint of the clinic's trusted encryption key. Use a dedicated keyring. Keep the recovery private key offline and separate. Pause photo edits during capture. Monitor nonzero exits, missing snapshots and age. Store snapshots in protected immutable storage and apply the clinic-approved retention policy. The script neither provisions storage nor deletes prior snapshots.

Run `bash ops/verify-backup.sh /private/snapshot-directory` on a separate recovery host with the key. The manifest checks accidental corruption. Verify provenance independently. Restore only trusted backups to a fresh isolated schema and empty private media folder, with outbound notifications disabled. Set the following variables to the isolated targets and use a private credential file. Never import into the live database.

```bash
set -euo pipefail
gpg --decrypt "$SNAPSHOT/database.sql.gz.gpg" | gzip -dc | mysql --defaults-file="$RESTORE_OPTIONS" "$EMPTY_SCHEMA"
gpg --decrypt "$SNAPSHOT/media.tar.gz.gpg" | tar -C "$EMPTY_MEDIA" -xzf -
```

Run the recovery checks above plus a comparison of reserved units with remaining holds, hold consumption with orders, review decisions, appointment duration, test history and photo integrity. Log recovery time and backup age. The GitHub test uses a disposable key, synthetic database and separate restore schema. It cannot enable provider backups.
