"""Auth blueprint — API-only.

The former server-rendered ``/auth/*`` pages now live in vizsciflow-frontend,
which renders them and delegates to the backend's ``/api/auth/*`` REST endpoints
(see ``app/main/authapi.py``). All that remains here is the request hook that
keeps ``last_seen`` fresh — no HTML, no routes.
"""
from flask_login import current_user

from . import auth


@auth.before_app_request
def before_request():
    if current_user.is_authenticated:
        current_user.ping()
