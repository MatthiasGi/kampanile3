from datetime import date

from directorium.utils import normalize_date
from django.utils.translation import gettext_lazy as _

from ..comparator_condition import ComparatorCondition


class DateCondition(ComparatorCondition):
    """A condition that compares the current date with a specified date using a comparator."""

    # Only day and month matter. In a leap year, February 29th always exists.
    YEAR = 2000

    @property
    def date(self) -> date | None:
        try:
            return normalize_date(
                self.YEAR, self.data.get("month"), self.data.get("day")
            )
        except (TypeError, ValueError):
            return None

    def validate(self):
        super().validate()
        if self.date is None:
            raise ValueError("Invalid date value")

    @property
    def left_operand(self) -> date:
        return date.today().replace(year=self.YEAR)

    @property
    def right_operand(self) -> date:
        return self.date

    class Meta:
        type = "date"
        label = _("Date condition")
        icon = "mdi mdi-calendar"
        sample_data = {"comparator": "eq", "day": 1, "month": 1}
        documentation = _(
            "Compares the current date with a specified date. Available comparators are: gt, gte, lt, lte, eq, and neq."
        )
