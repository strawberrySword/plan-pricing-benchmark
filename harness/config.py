"""Connection config for the harness.

Defaults match phase-2 docker-compose (port 5433, user/db `bench`). Override
via env vars to point at a different instance.
"""

from __future__ import annotations

import os

PG_DSN = os.environ.get(
    "BD_PG_DSN",
    "postgresql://bench:bench@localhost:5433/bench",
)

# Cassandra (phase 3 — not yet provisioned). Defaults assume a local
# `docker run cassandra:5` once we wire it up. Astra would override
# CONTACTS to the secure-connect-bundle path.
CASSANDRA_CONTACTS = tuple(
    h.strip() for h in os.environ.get("BD_CASSANDRA_CONTACTS", "127.0.0.1").split(",") if h.strip()
)
CASSANDRA_PORT = int(os.environ.get("BD_CASSANDRA_PORT", "9042"))
CASSANDRA_KEYSPACE = os.environ.get("BD_CASSANDRA_KEYSPACE", "bench")
