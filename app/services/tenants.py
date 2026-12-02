from __future__ import annotations

import os
import uuid
from dataclasses import dataclass

NAMESPACE = uuid.UUID("6f9619ff-8b86-d011-b42d-00c04fc964ff")

DEMO_ORG_ID = uuid.uuid5(NAMESPACE, "org:demo-member-space")
DEMO_SITE_ID = uuid.uuid5(NAMESPACE, "site:demo-shanghai")


@dataclass(frozen=True)
class Tenant:
    org_id: uuid.UUID
    site_id: uuid.UUID


def active_tenants() -> list[Tenant]:
    """Tenants served by the scheduled job.

    The list is a stand-in for the S2-IAM organization directory. A deployment
    can override it with a comma separated list of ``org:site`` identifiers.
    """
    raw = os.environ.get("REPORT_TENANTS", "").strip()
    if not raw:
        return [Tenant(DEMO_ORG_ID, DEMO_SITE_ID)]
    tenants: list[Tenant] = []
    for item in raw.split(","):
        org, _, site = item.strip().partition(":")
        if not org or not site:
            continue
        tenants.append(Tenant(uuid.UUID(org), uuid.UUID(site)))
    return tenants
