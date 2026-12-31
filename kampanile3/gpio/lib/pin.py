import logging
import time

import digitalio
from adafruit_debouncer import Debouncer

from ..models import Input

logger = logging.getLogger(__name__)


class Pin:
    def __init__(self, input: Input):
        self.input = input
        self.pin = digitalio.DigitalInOut(input.board_pin)
        self.last_trigger = float("-inf")

    def deinit(self):
        self.pin.deinit()

    def update_settings(self):
        self.input.refresh_from_db()
        self.pin.switch_to_input(pull=self.input.pull_setting)
        # Only valid after the pull resistor has been set
        self.last_value = self.pin.value
        self.debouncer = Debouncer(self.pin) if self.input.debounce else None

    def trigger(self):
        now = time.monotonic()
        if now - self.last_trigger < self.input.deadtime / 1000:
            return
        self.last_trigger = now
        try:
            # The striker and its carillon might have changed in the meantime
            self.input.refresh_from_db()
            self.input.trigger()
        except Exception:
            # Otherwise the thread would die and no input would be monitored
            logger.exception("Input %s could not be triggered", self.input.pk)

    def check(self):
        # Also during the deadtime, otherwise releasing a button would only be
        # noticed afterwards and trigger again.
        if self.debouncer:
            self._check_debouncer()
        else:
            self._check_signal()

    def _check_debouncer(self):
        self.debouncer.update()
        if not (self.debouncer.fell or self.debouncer.rose):
            return
        match self.input.behaviour:
            case Input.Behaviour.ON_INPUT_CHANGE:
                self.trigger()
            case Input.Behaviour.ON_INPUT_HIGH if self.debouncer.rose:
                self.trigger()
            case Input.Behaviour.ON_INPUT_LOW if self.debouncer.fell:
                self.trigger()

    def _check_signal(self):
        current_value = self.pin.value
        if current_value == self.last_value:
            return
        self.last_value = current_value
        match self.input.behaviour:
            case Input.Behaviour.ON_INPUT_CHANGE:
                self.trigger()
            case Input.Behaviour.ON_INPUT_HIGH if current_value:
                self.trigger()
            case Input.Behaviour.ON_INPUT_LOW if not current_value:
                self.trigger()
