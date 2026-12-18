"""Compatibility shim forwarding to storage.fts (v7.0)."""
from storage.fts import (  # noqa: F401
    add_heartbeat_item,
    build_system_instruction,
    log_turn,
    search_memory,
)
