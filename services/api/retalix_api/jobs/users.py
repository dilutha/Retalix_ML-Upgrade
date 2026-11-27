"""Create Supabase Auth users and assign platform roles (administration / local setup).

Users are created through the Supabase Auth admin API with the service-role key (job environment only). The
`on_auth_user_created` trigger creates the profile with the `viewer` role; this job then sets the requested role.

Usage:
    python -m retalix_api.jobs.users create --email a@b.com --role planner [--password ...] [--name "Pat Planner"]
    python -m retalix_api.jobs.users set-role --email a@b.com --role admin
If --password is omitted, a random password is generated and printed once.
"""
from __future__ import annotations

import json
import secrets

import httpx
from sqlalchemy import text

from ..core.config import get_settings
from ..database.session import get_engine
from .common import setup

ROLES = ("admin", "planner", "analyst", "viewer")


def _admin_headers() -> tuple[str, dict[str, str]]:
    settings = get_settings()
    if not settings.supabase_url or not settings.supabase_service_role_key:
        raise RuntimeError("SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY are required")
    key = settings.supabase_service_role_key.get_secret_value()
    return settings.supabase_url.rstrip("/"), {"Authorization": f"Bearer {key}", "apikey": key}


def set_role(email: str, role: str) -> str:
    if role not in ROLES:
        raise ValueError(f"role must be one of {ROLES}")
    with get_engine().begin() as conn:
        user_id = conn.execute(text("select id from profiles where lower(email) = lower(:e)"), {"e": email}).scalar()
        if user_id is None:
            raise LookupError(f"no profile for {email}")
        conn.execute(text("insert into user_roles (user_id, role) values (:u, cast(:r as app_role)) "
                          "on conflict (user_id) do update set role = excluded.role"), {"u": user_id, "r": role})
    return str(user_id)


def create_user(email: str, role: str, password: str | None = None, name: str | None = None) -> dict:
    base, headers = _admin_headers()
    generated = password is None
    password = password or secrets.token_urlsafe(14)
    response = httpx.post(f"{base}/auth/v1/admin/users", headers=headers, timeout=30, json={
        "email": email, "password": password, "email_confirm": True,
        "user_metadata": {"full_name": name} if name else {}})
    if response.status_code == 422 and "already" in response.text.lower():
        user_id = set_role(email, role)
        return {"email": email, "user_id": user_id, "role": role, "created": False}
    response.raise_for_status()
    user_id = set_role(email, role)
    result = {"email": email, "user_id": user_id, "role": role, "created": True}
    if generated:
        result["password"] = password
    return result


def main(argv=None) -> None:
    parser = setup("Manage platform users.")
    sub = parser.add_subparsers(dest="command", required=True)
    create = sub.add_parser("create")
    create.add_argument("--email", required=True)
    create.add_argument("--role", required=True, choices=ROLES)
    create.add_argument("--password")
    create.add_argument("--name")
    role = sub.add_parser("set-role")
    role.add_argument("--email", required=True)
    role.add_argument("--role", required=True, choices=ROLES)
    args = parser.parse_args(argv)
    if args.command == "create":
        print(json.dumps(create_user(args.email, args.role, args.password, args.name)))
    else:
        print(json.dumps({"user_id": set_role(args.email, args.role), "role": args.role}))


if __name__ == "__main__":
    main()
