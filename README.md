# Rydon Optical Clinic

The Django application in `backend/` provides clinic APIs, input validation, customer registration, separate customer and clinic login, password reset, logout, protected dashboards, appointment management screens, and customer records/account management.

Start with [backend setup](backend/README.md). Customer login is `/login/`; staff and owner login is `/clinic/login/` and is intentionally absent from public navigation. Signed-in users can access `/appointments/`; the team can record walk-ins and review change requests.

The root `index.html`, `customer.html` and `team.html` remain static design previews. They do not authenticate users or submit clinic transactions. Run Django to use working accounts and appointments. Other operation screens still need frontend integration.

The application uses Python/Django, HTML/CSS/JavaScript, and MySQL for deployment. All 55 automated Django tests passed locally using SQLite and synthetic data. Production deployment, MySQL concurrency, SMTP and clinic acceptance remain outstanding. See [the completion plan](COMPLETION_PLAN.md).

No real clinic records, credentials, or API keys are included.

Customer management is available to the team at `/clinic/customers/`; customers can view their own records at `/account/profile/`. Apply backend migration `0005` before rollout; existing browser sessions will need to sign in again.

Product Management is available to Owner/Admin at `/clinic/products/` and categories at `/clinic/categories/`. Staff can manage stock through the inventory screens. Customers browse `/eyewear/`. Apply migrations 0006–0007; see the backend README for compatibility and deployment notes.
