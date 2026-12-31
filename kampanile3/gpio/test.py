import time
from unittest.mock import MagicMock, patch

from carillon.models import Carillon, Striker
from django.db import IntegrityError
from django.test import TestCase
from django.test.utils import skipUnless

from .lib import INPUT_PINS, check_inputs, load_inputs
from .lib.pin import Pin
from .models import Input
from .signals import input_triggered


def _check_inputs():
    import microcontroller

    if microcontroller.chip_id is None:
        return False

    from .forms import get_board_pins

    return sum(1 for _ in get_board_pins()) > 1


class InputTestCase(TestCase):
    @skipUnless(_check_inputs(), "No board detected")
    def test_unique_pin(self):
        Input.objects.create(name="Input 1", pin="D1", active=True)
        # Inactive inputs can share pins
        Input.objects.create(name="Input 2", pin="D1", active=False)
        # Active inputs can share pins if one is empty
        Input.objects.create(name="Input 3", pin="", active=True)
        Input.objects.create(name="Input 4", pin="", active=True)
        # Active inputs cannot share pins
        self.assertRaises(
            IntegrityError, Input.objects.create, name="Input 5", pin="D1", active=True
        )

    def test_trigger_without_striker(self):
        receiver = MagicMock()
        input_triggered.connect(receiver)
        self.addCleanup(input_triggered.disconnect, receiver)
        Input(name="Input").trigger()
        receiver.assert_called_once()

    def test_trigger_with_striker(self):
        input = Input(name="Input", striker=Striker(name="Striker"))
        with patch.object(Striker, "check_rules") as check_rules:
            input.trigger()
        check_rules.assert_called_once_with()

    def test_striker_is_deleted(self):
        striker = Striker.objects.create(name="Striker")
        input = Input.objects.create(name="Input", striker=striker)
        striker.delete()
        input.refresh_from_db()
        self.assertIsNone(input.striker)


class PinTestCase(TestCase):
    def setUp(self):
        # Allows for running the tests without a board
        patcher = patch.object(Input, "board_pin", None)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _count_triggers(self, behaviour, debounce, levels):
        """Return how often the input was triggered after each level change."""
        input = Input.objects.create(
            name="Input", behaviour=behaviour, debounce=debounce
        )
        with (
            patch("gpio.lib.pin.digitalio.DigitalInOut") as io,
            patch.object(Input, "trigger") as trigger,
        ):
            io.return_value.value = levels[0]
            pin = Pin(input)
            pin.update_settings()
            counts = []
            for level in levels[1:]:
                io.return_value.value = level
                pin.check()
                time.sleep(0.015)  # Longer than the interval of the debouncer
                pin.check()
                counts.append(trigger.call_count)
        return counts

    def test_behaviours(self):
        levels = [True, False, True]
        for behaviour, expected in (
            (Input.Behaviour.ON_INPUT_LOW, [1, 1]),
            (Input.Behaviour.ON_INPUT_HIGH, [0, 1]),
            (Input.Behaviour.ON_INPUT_CHANGE, [1, 2]),
        ):
            for debounce in (True, False):
                with self.subTest(behaviour=behaviour, debounce=debounce):
                    self.assertEqual(
                        self._count_triggers(behaviour, debounce, levels), expected
                    )

    def test_error_does_not_stop_monitoring(self):
        input = Input.objects.create(name="Input", debounce=False)
        with (
            patch("gpio.lib.pin.digitalio.DigitalInOut"),
            patch.object(Input, "trigger", side_effect=RuntimeError),
            self.assertLogs("gpio.lib.pin", "ERROR"),
        ):
            pin = Pin(input)
            pin.update_settings()
            pin.trigger()

    def test_trigger_uses_current_carillon(self):
        with patch.object(Carillon, "send_volume_message"):
            carillon = Carillon.objects.create(name="Carillon")
            striker = Striker.objects.create(name="Striker", carillon=carillon)
            input = Input.objects.create(name="Input", striker=striker)
            active = []
            with (
                patch("gpio.lib.pin.digitalio.DigitalInOut"),
                patch.object(
                    Striker,
                    "check_rules",
                    lambda self: active.append(self.carillon.active),
                ),
            ):
                pin = Pin(input)
                pin.trigger()
                Carillon.objects.update(active=False)
                pin.trigger()
        self.assertEqual(active, [True, False])

    def test_broken_input_is_deactivated(self):
        with patch("gpio.lib.load_inputs"):
            broken = Input.objects.create(name="Broken", pin="D1")
            working = Input.objects.create(name="Working", pin="D2")

        def board_pin(input):
            return MagicMock(id=input.pin)

        def open_pin(pin):
            if pin.id == "D1":
                raise RuntimeError("busy")
            return MagicMock()

        with (
            patch.dict(INPUT_PINS, clear=True),
            patch.object(Input, "board_pin", property(board_pin)),
            patch("gpio.lib.pin.digitalio.DigitalInOut", side_effect=open_pin),
            self.assertLogs("gpio.lib", "ERROR"),
        ):
            load_inputs()
            self.assertEqual(list(INPUT_PINS), ["D2"])
        broken.refresh_from_db()
        working.refresh_from_db()
        self.assertEqual((broken.active, broken.error), (False, "busy"))
        self.assertTrue(working.active)

    def test_release_during_deadtime(self):
        for debounce in (True, False):
            input = Input.objects.create(name="Input", debounce=debounce, deadtime=5000)
            with (
                self.subTest(debounce=debounce),
                patch("gpio.lib.pin.time") as clock,
                patch("gpio.lib.pin.digitalio.DigitalInOut") as io,
                patch.object(Input, "trigger") as trigger,
            ):
                io.return_value.value = True
                pin = Pin(input)
                pin.update_settings()
                for now, level, expected in (
                    (100, False, 1),  # Press
                    (101, True, 1),  # Release during the deadtime
                    (106, True, 1),  # Deadtime is over
                    (107, False, 2),  # Next press
                ):
                    clock.monotonic.return_value = now
                    io.return_value.value = level
                    for _ in range(3):
                        pin.check()
                        time.sleep(0.015)
                    self.assertEqual(trigger.call_count, expected)

    def test_pull_does_not_trigger(self):
        input = Input.objects.create(name="Input", debounce=False)
        with (
            patch("gpio.lib.pin.digitalio.DigitalInOut") as io,
            patch.object(Input, "trigger") as trigger,
        ):
            pin = io.return_value
            pin.value = False
            pin.switch_to_input.side_effect = lambda pull: setattr(pin, "value", True)
            monitored = Pin(input)
            monitored.update_settings()
            monitored.check()
        trigger.assert_not_called()

    def test_check_survives_changes_and_errors(self):
        broken, second = MagicMock(), MagicMock()

        def check():
            INPUT_PINS.pop(3)
            raise RuntimeError

        broken.check.side_effect = check
        pins = {1: broken, 2: second, 3: MagicMock()}
        with (
            patch.dict(INPUT_PINS, pins, clear=True),
            patch("gpio.lib.time.sleep"),
            self.assertLogs("gpio.lib", "ERROR"),
        ):
            check_inputs()
        second.check.assert_called_once()
