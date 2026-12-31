import logging

import mido
from django import forms
from django.utils.translation import gettext_lazy as _
from frontend.forms import HorizontalModelForm

from .models import Carillon, Rule, Song, Striker
from .widgets import RuleConditionWidget

logger = logging.getLogger(__name__)


def get_midi_ports():
    yield ("", "---------")
    try:
        ports = mido.get_output_names()
    except Exception:  # rtmidi has its own errors if there is no MIDI system
        logger.exception("The MIDI ports could not be listed")
        ports = []
    for port in ports:
        yield (port, port)


class CarillonForm(HorizontalModelForm):
    """This form allows the user to select a MIDI port from available ports."""

    list_url = "carillon:carillons:list"

    port_name = forms.ChoiceField(
        widget=forms.Select,
        choices=get_midi_ports,
        required=False,
    )

    class Meta:
        model = Carillon
        fields = ["name", "port_name", "active", "default", "volume"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Keep the saved port, even if it is not available at the moment
        saved = (self.instance.port_name, self.instance.port_name)
        choices = list(get_midi_ports())
        if saved[0] and saved not in choices:
            choices.append(saved)
        self.fields["port_name"].choices = choices


class StrikerForm(HorizontalModelForm):
    list_url = "carillon:strikers:list"

    class Meta:
        model = Striker
        fields = ["name", "check_type", "carillon", "priority"]


class SongForm(HorizontalModelForm):
    """Form for creating or updating a song."""

    list_url = "carillon:songs:list"

    class Meta:
        model = Song
        fields = ["name", "slug", "file", "transpose", "tempo_multiplier"]

    def clean(self):
        data = super().clean()
        file = data.get("file")
        if not file:
            return data

        try:
            file.open("rb")
            messages = mido.MidiFile(file=file)
            notes = [msg.note for msg in messages if msg.type == "note_on"]
        except Exception:  # mido raises all kinds of errors for broken files
            notes = []
        if not notes:
            self.add_error("file", _("This is not a MIDI file containing notes."))
            return data

        transpose = data.get("transpose") or 0
        if min(notes) + transpose < 0 or max(notes) + transpose > 127:
            self.add_error(
                "transpose", _("Some notes would be outside of the MIDI range.")
            )
        return data


class RuleForm(HorizontalModelForm):
    class Meta:
        model = Rule
        fields = [
            "striker",
            "name",
            "priority",
            "cancel_following",
            "condition",
            "song",
            "repeat",
        ]
        widgets = {
            "condition": RuleConditionWidget(),
            "striker": forms.HiddenInput(),
        }

    def __init__(self, *args, striker=None, **kwargs):
        self.striker = striker
        super().__init__(*args, **kwargs)

    def get_cancel_url(self) -> str:
        return (self.instance if self.instance.pk else self.striker).get_absolute_url()
