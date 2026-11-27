"""Role -> permission map. Returned to the frontend for showing/hiding UI only; the API and RLS enforce."""

_VIEWER = ["catalogue:read", "predictions:read", "explanations:read", "reviews:read", "models:read"]
_ANALYST = _VIEWER + ["models:metrics", "monitoring:read", "predictions:run", "whatif:run", "data:read"]
_PLANNER = _VIEWER + ["models:metrics", "monitoring:read", "predictions:run", "whatif:run", "reviews:write"]
_ADMIN = sorted(set(_ANALYST + _PLANNER + ["admin:users", "admin:audit"]))

PERMISSIONS: dict[str, list[str]] = {"viewer": _VIEWER, "analyst": _ANALYST, "planner": _PLANNER, "admin": _ADMIN}


def permissions_for(role: str) -> list[str]:
    return sorted(PERMISSIONS.get(role, []))
