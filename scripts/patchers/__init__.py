"""Format-specific data patchers used by LucidV's build pipeline."""

from .ai_xml import (
    apply_agitated_responses_edit,
    apply_agitated_triggers_edit,
    apply_combatbehaviour_edit,
    apply_loadouts_edit,
    apply_pedperception_edit,
    apply_weapons_edit,
)
from .common import LucidVError, split_ending, value_to_str
from .events import apply_events_edit
from .scenarios import apply_modelsets_edit, apply_scenarios_edit
from .text_tables import apply_popcycle_edit, apply_relationships_edit
from .timecycle import apply_tcmods_edit, apply_timecycle_edit
from .traffic import apply_vehicle_ai_handling_edit
from .visualsettings import apply_visualsettings_edit
from .weather import apply_weather_xml_edit

__all__ = [
    "LucidVError",
    "split_ending",
    "value_to_str",
    "apply_timecycle_edit",
    "apply_tcmods_edit",
    "apply_visualsettings_edit",
    "apply_combatbehaviour_edit",
    "apply_pedperception_edit",
    "apply_loadouts_edit",
    "apply_agitated_responses_edit",
    "apply_agitated_triggers_edit",
    "apply_weapons_edit",
    "apply_modelsets_edit",
    "apply_scenarios_edit",
    "apply_popcycle_edit",
    "apply_relationships_edit",
    "apply_vehicle_ai_handling_edit",
    "apply_events_edit",
    "apply_weather_xml_edit",
]
