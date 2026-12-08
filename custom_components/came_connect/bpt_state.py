"""Shared state for optional doorbell entities."""
SIGNAL = "came_bpt_ring_state_"


def initial_state():
    return {"connected": False, "ringing": False}
