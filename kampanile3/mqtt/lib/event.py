"""Event entity, which is not provided by `ha_mqtt_discoverable`."""

import json
from typing import Any

from ha_mqtt_discoverable import Discoverable, EntityInfo


class EventInfo(EntityInfo):
    """Information about the event entity."""

    component: str = "event"
    event_types: list[str]
    """All event types that may be sent by this entity."""


class Event(Discoverable[EventInfo]):
    """Implements an MQTT event:
    https://www.home-assistant.io/integrations/event.mqtt/
    """

    def trigger(self, event_type: str) -> None:
        """Send an event to Home Assistant."""
        if event_type not in self._entity.event_types:
            raise ValueError(f"Invalid event type: {event_type}")
        # Never retained, otherwise the last event would be replayed whenever
        # Home Assistant reconnects.
        payload: dict[str, Any] = {"event_type": event_type}
        self._update_state(json.dumps(payload), retain=False, force_update=True)
