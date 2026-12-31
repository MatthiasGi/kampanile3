from datetime import datetime
from unittest.mock import patch

from django.test import TestCase

from . import build_condition


class FrozenTimeTestCase(TestCase):
    """Stops the clock, so that no test fails if the minute changes meanwhile."""

    MODULES = ("hour_modulo", "minute", "minute_modulo", "time", "weekday")

    def setUp(self):
        now = datetime.now()
        targets = [f"{__package__}.date.{m}_condition" for m in self.MODULES]
        for target in (*targets, type(self).__module__):
            patcher = patch(f"{target}.datetime", wraps=datetime)
            patcher.start().now.return_value = now
            self.addCleanup(patcher.stop)


class ConditionTestCase(TestCase):
    def test_build_invalid_type(self):
        self.assertRaises(ValueError, build_condition, {"type": "invalid"})

    def test_empty_condition(self):
        condition = build_condition({})
        self.assertTrue(condition.is_met)
