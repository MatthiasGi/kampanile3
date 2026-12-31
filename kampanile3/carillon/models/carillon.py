import logging
from dataclasses import dataclass, field
from threading import Event, RLock, Thread

import mido
import mido.backends.rtmidi
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models.signals import post_save
from django.dispatch import receiver
from django.urls import reverse
from django.utils.translation import gettext_lazy as _

from ..signals import carillon_play, carillon_stop

logger = logging.getLogger(__name__)

CARILLON_SINGLETON_DATA = {}

# Songs are started from several threads: schedule, GPIO, MQTT and web
PLAY_LOCK = RLock()


class Carillon(models.Model):
    """A model that does the actual playing of MIDI files."""

    @dataclass
    class SingletonData:
        """Object to hold singleton data that should be unique for carillons."""

        port: mido.backends.rtmidi.Output | None = None
        """The MIDI output port for this carillon."""

        port_name: str = ""
        """The configured name with which the port was opened."""

        thread: Thread | None = None
        """The thread that is currently playing a song on this carillon."""

        priority: int = 0
        """The priority of the current song being played on this carillon."""

        stopped: Event = field(default_factory=Event)
        """Set to stop the current song, every song gets its own event."""

    name = models.CharField(
        max_length=255,
        verbose_name=_("Name"),
    )
    """The name of the carillon for a friendly display."""

    port_name = models.CharField(
        max_length=255,
        verbose_name=_("Port Name"),
        help_text=_("The name of the serial port used to connect to the carillon."),
        blank=True,
        default="",
    )
    """The name of the serial port that should be used for the output."""

    default = models.BooleanField(
        default=False,
        verbose_name=_("Default"),
        help_text=_(
            "Whether this carillon is the default carillon. Only one carillon can be the default. If activated here, another carillon that was the default will loose that status."
        ),
    )
    """Whether this carillon is the default carillon."""

    active = models.BooleanField(
        default=True,
        verbose_name=_("Active"),
        help_text=_(
            "Whether this carillon is active and can be used. May be deactivated to mute all songs."
        ),
    )
    """Whether this carillon is active and can be used. If it is not active, no songs will be played."""

    volume = models.PositiveSmallIntegerField(
        default=127,
        validators=[MinValueValidator(0), MaxValueValidator(127)],
        verbose_name=_("Volume"),
        help_text=_("The volume of the carillon (0-127)."),
    )
    """The volume of the carillon (0-127), after a restart the carillon tries to reapply the volume."""

    @property
    def _singleton_data(self) -> SingletonData:
        """Get the singleton data for this carillon."""
        if self.pk not in CARILLON_SINGLETON_DATA:
            CARILLON_SINGLETON_DATA[self.pk] = Carillon.SingletonData()
        return CARILLON_SINGLETON_DATA[self.pk]

    @property
    def port(self) -> mido.backends.rtmidi.Output:
        """Get the MIDI port for this carillon."""
        data = self._singleton_data
        if data.port and data.port_name != self.port_name:
            self.stop()
            data.port.close()
        if not data.port or data.port.closed:
            data.port = mido.open_output(self.port_name or None)
            data.port_name = self.port_name
        return data.port

    @staticmethod
    def get_default() -> "Carillon":
        """Get the default carillon."""
        return Carillon.objects.filter(default=True).first()

    def hit(self, note: int):
        """Hit a note on the carillon."""
        self.port.send(mido.Message("note_on", note=note))
        self.port.send(mido.Message("note_off", note=note))

    def play(self, messages: list[mido.Message], priority: int = 0) -> bool:
        """
        Play a list of MIDI messages on the carillon. If a song is already
        playing, it will be aborted if the priority is higher than the current
        song's priority. Returns if the song was started or not.
        """
        if not self.active:
            return False
        with PLAY_LOCK:
            self.send_volume_message()
            data = self._singleton_data
            if data.thread and data.thread.is_alive():
                if data.priority >= priority:
                    return False
                self.stop()

            self.port  # Trying to open the port to ensure it is ready for use.
            data.priority = priority
            data.stopped = Event()
            data.thread = Thread(
                target=self._threaded_play, args=(messages, data.stopped)
            )
            # Before the start, as a short song might end immediately
            carillon_play.send(sender=self.__class__, carillon=self, priority=priority)
            data.thread.start()
            return True

    def send_volume_message(self):
        """Sends a MIDI-message to set the volume of the carillon."""
        if self.volume is None:
            return
        self.port.send(mido.Message("control_change", control=7, value=self.volume))

    def _threaded_play(self, messages: list[mido.Message], stopped: Event):
        """Internal method to play MIDI messages in a separate thread."""
        try:
            for msg in messages:
                if stopped.wait(msg.time):
                    return
                if msg.type == "note_on" and msg.velocity != 0:
                    self.hit(msg.note)
        except Exception:
            logger.exception("Song on carillon %s was aborted", self.pk)
        carillon_stop.send(sender=self.__class__, carillon=self)

    def stop(self):
        """Stop the current song playing on the carillon."""
        with PLAY_LOCK:
            data = self._singleton_data
            if not data.thread or not data.thread.is_alive():
                return
            data.stopped.set()
            data.thread.join()
            data.port.reset()
            carillon_stop.send(sender=self.__class__, carillon=self)

    def save(self, *args, update_fields=None, **kwargs):
        """Override save to ensure only one carillon is default."""
        if self.default and (update_fields is None or "default" in update_fields):
            others = Carillon.objects.exclude(pk=self.pk)
            others.filter(default=True).update(default=False)
        super().save(*args, update_fields=update_fields, **kwargs)

    def get_absolute_url(self):
        return reverse("carillon:carillons:detail", kwargs={"pk": self.pk})

    def __str__(self) -> str:
        return self.name

    class Meta:
        verbose_name = _("Carillon")
        verbose_name_plural = _("Carillons")


@receiver(post_save, sender=Carillon)
def _carillon_post_save(instance: Carillon, **kwargs):
    if not instance.active:
        instance.stop()
    try:
        instance.send_volume_message()
    except OSError:
        # The settings are saved, the volume is sent again before each song
        logger.exception("Volume of carillon %s could not be sent", instance.pk)
