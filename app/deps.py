from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Header

from .errors import ApiError
from .services.tenants import DEMO_ORG_ID


@dataclass(frozen=True)
class Principal:
    user_id: str
    permissions: frozenset[str]
    org_id: uuid.UUID

    def require(self, permission: str) -> None:
        if permission not in self.permissions:
            raise ApiError(
                403,
                "permission_denied",
                f"Permission {permission!r} is required for this action.",
            )


def get_principal(
    x_user_id: Annotated[str | None, Header(alias="X-User-Id")] = None,
    x_permissions: Annotated[str | None, Header(alias="X-Permissions")] = None,
    x_org_id: Annotated[str | None, Header(alias="X-Org-Id")] = None,
) -> Principal:
    """S2-IAM stub.

    The real deployment replaces this dependency with the IAM token exchange.
    The stub reads the verified user id, the permission set and the active
    organization from request headers so every authorization path is testable.
    """
    if not x_user_id:
        raise ApiError(
            401,
            "unauthenticated",
            "The X-User-Id header is required; it is the S2-IAM stub identity.",
        )
    permissions = frozenset(
        item.strip() for item in (x_permissions or "").split(",") if item.strip()
    )
    if x_org_id:
        try:
            org_id = uuid.UUID(x_org_id)
        except ValueError as exc:
            raise ApiError(422, "invalid_org_id", "X-Org-Id must be a UUID.") from exc
    else:
        org_id = DEMO_ORG_ID
    return Principal(user_id=x_user_id.strip(), permissions=permissions, org_id=org_id)


PrincipalDep = Annotated[Principal, Depends(get_principal)]
