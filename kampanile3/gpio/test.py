import time
from unittest.mock import MagicMock, patch

from carillon.models import Striker
from django.db import IntegrityError
from django.test import TestCase
from django.test.utils import skipUnless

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
