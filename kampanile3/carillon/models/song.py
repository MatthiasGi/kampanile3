import mido
from django.core.validators import MinValueValidator
from django.db import models
from django.urls import reverse
from django.utils.translation import gettext_lazy as _


class Song(models.Model):
    """Model to store a MIDI-file based song."""

    name = models.CharField(max_length=255, verbose_name=_("Name"), unique=True)
    """The name of the song for a friendly display."""

    slug = models.SlugField(
        max_length=50,
        unique=True,
        verbose_name=_("Slug"),
        help_text=_("Unique identifier for the song to e.g. access it via API."),
    )
    """A unique slug to identify the song or address it e.g. via API."""

    file = models.FileField(upload_to="carillon/songs/", verbose_name=_("MIDI file"))
    """The actual MIDI file containing the song."""

    transpose = models.IntegerField(
        default=0,
        verbose_name=_("Transpose"),
        help_text=_("Transposition in semitones, e.g. -12 for one octave down."),
    )
    """The number of semitones to transpose the song."""

    tempo_multiplier = models.FloatField(
        default=1.0,
        validators=[MinValueValidator(0.01)],
        verbose_name=_("Tempo Multiplier"),
        help_text=_(
            "A multiplier for the tempo of the song. This can be used to speed up or slow down the song."
        ),
    )
    """A multiplier for the tempo of the song. This can be used to speed up or slow down the song."""

    @property
    def tempo_percentage(self) -> int:
        """Returns the tempo as a percentage of the original tempo."""
        return int(self.tempo_multiplier * 100)

    @property
    def midiFile(self) -> mido.MidiFile:
        """Simply returns the MIDI-file as a `mido.MidiFile` object."""
        return mido.MidiFile(self.file.path)

    @property
    def fileTempo(self) -> int:
        """The first tempo in the file or the default of the MIDI standard."""
        for msg in self.midiFile:
            if msg.type == "set_tempo":
                return msg.tempo
        return mido.bpm2tempo(120)

    def bpm(self) -> float:
        """Returns the BPM (Beats Per Minute) of the song."""
        return mido.tempo2bpm(self.fileTempo)

    @property
    def midi(self) -> list[mido.Message]:
        """A list of MIDI-messages from the file.

        The returned list has already transposed notes and adjusted timing.
        """
        messages: list[mido.Message] = []
        time = 0
        # Iterating over the file merges all tracks and converts ticks to seconds
        for msg in self.midiFile:
            time += msg.time / self.tempo_multiplier
            if msg.type not in ("note_on", "note_off"):
                continue
            messages.append(msg.copy(time=time, note=msg.note + self.transpose))
            time = 0
        return messages

    def get_absolute_url(self):
        return reverse("carillon:songs:detail", kwargs={"pk": self.pk})

    def __str__(self) -> str:
        return self.name

    class Meta:
        verbose_name = _("Song")
        verbose_name_plural = _("Songs")
