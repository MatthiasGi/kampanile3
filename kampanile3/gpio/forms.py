import microcontroller
from django import forms
from frontend.forms import HorizontalModelForm

from .models import Input


def get_board_pins():
    import board

    yield ("", "---------")
    for pin in dir(board):
        if isinstance(getattr(board, pin), microcontroller.Pin):
            yield (pin, pin)


class InputForm(HorizontalModelForm):
    """This form allows the user to select a board pin from available pins."""

    list_url = "gpio:inputs:list"

    pin = forms.ChoiceField(
        widget=forms.Select,
        choices=get_board_pins,
        required=False,
    )

    class Meta:
        model = Input
        fields = [
            "name",
            "pin",
            "active",
            "pull",
            "debounce",
            "deadtime",
            "striker",
            "behaviour",
            "event_class",
        ]
