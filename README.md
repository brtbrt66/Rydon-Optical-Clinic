# Rydon Optical Clinic

The Django application in `backend/` provides clinic APIs, input validation, customer registration, separate customer and clinic login, password reset, logout, and protected dashboards.

Start with [backend setup](backend/README.md). Customer login is `/login/`; staff and owner login is `/clinic/login/` and is intentionally absent from public navigation.

The root `index.html`, `customer.html` and `team.html` remain static design previews. They do not authenticate users or submit clinic transactions. Run Django to use the working login and protected pages. Further operation screens still need frontend integration.

The application uses Python/Django, HTML/CSS/JavaScript, and MySQL for deployment. Local tests use SQLite. No real clinic records, credentials, or API keys are included.
