"""Publishes GPIO inputs, e.g. a doorbell, as event entities."""

import logging

from django.db.models.signals import post_delete, post_save
from gpio.models import Input
from gpio.signals import input_triggered

from .event import Event, EventInfo
from .module import Module

logger = logging.getLogger(__name__)

# Home Assistant expects a doorbell to send "ring"
EVENT_TYPES = {
    Input.EventClass.BUTTON: "press",
    Input.EventClass.DOORBELL: "ring",
}


class GPIO(Module):
    def init_sensors(self):
        self._events: dict[int, Event] = {}
        self._update_inputs()

        # Django only keeps weak references by default, the receivers would be
        # lost immediately.
        input_triggered.connect(self._handle_input_triggered, weak=False)
        post_save.connect(self._handle_input_changed, sender=Input, weak=False)
        post_delete.connect(self._handle_input_changed, sender=Input, weak=False)

    def _update_inputs(self):
        inputs = {input.pk: input for input in Input.objects.filter(active=True)}

        for pk in set(self._events) - set(inputs):
            self.remove(self._events.pop(pk))

        for pk, input in inputs.items():
            info = EventInfo(
                # The name defines the topic, so it has to be unique and stable
                name=f"gpio_{pk}",
                display_name=input.name,
                device_class=input.event_class,
                event_types=[EVENT_TYPES[input.event_class]],
                unique_id=self.unique_id(f"gpio_{pk}"),
                device=self.device,
            )
            if pk not in self._events:
                self._events[pk] = Event(self.settings_for(info))
                self.announce(self._events[pk])
            elif self._events[pk]._entity != info:
                self._events[pk]._entity = info
                self._events[pk].write_config()

    def _handle_input_changed(self, **kwargs):
        try:
            self._update_inputs()
        except OSError:
            # The input is saved and gets published with the next change
            logger.exception("The inputs could not be published")

    def _handle_input_triggered(self, input: Input, **kwargs):
        if input.pk in self._events:
            self._events[input.pk].trigger(EVENT_TYPES[input.event_class])
