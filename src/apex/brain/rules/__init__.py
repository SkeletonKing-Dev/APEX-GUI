"""Rule catalogue. Each rule declares its capabilities, preconditions, edit scenario and invariant."""
from . import hole_position

CATALOGUE = {hole_position.RULE_ID: hole_position}
