"""Adding functionality to play selected songs via MQTT"""

from django.db.models.signals import post_delete, post_save
from django.utils.translation import gettext
from ha_mqtt_discoverable.sensors import (
    Button,
    ButtonInfo,
    Number,
    NumberInfo,
    Select,
    SelectInfo,
)
from paho.mqtt.client import Client, MQTTMessage

from .module import Module


class Jukebox(Module):
    def init_sensors(self):
        self._selected_song = None
        self._priority = 0

        self._init_song_select()
        self._init_play_button()
        self._init_stop_button()
        self._init_priority_number()

        from carillon.models import Song

        # Django only keeps weak references by default, the receivers would be
        # lost immediately.
        post_save.connect(self._update_songs, sender=Song, weak=False)
        post_delete.connect(self._update_songs, sender=Song, weak=False)

    def _init_song_select(self):
        from carillon.models import Song

        info = SelectInfo(
            name=gettext("Song"),
            options=[],
            device=self.device,
            unique_id=self.unique_id("song_selection"),
        )

        def on_change(client: Client, userdata, message: MQTTMessage):
            song_name = message.payload.decode()
            try:
                song = Song.objects.get(name=song_name)
                self._selected_song = song
                self.song_select.select_option(song_name)
            except Song.DoesNotExist:
                self._selected_song = None

        self.song_select = Select(self.settings_for(info), on_change, retain=True)
        self.announce(self.song_select)
        self._update_songs()

    def _update_songs(self, **kwargs):
        """Publish the current songs, but keep the selection if possible."""
        from carillon.models import Song

        songs = list(Song.objects.all())
        selected_pk = self._selected_song.pk if self._selected_song else None
        # Reloading the selection, as the song might have been renamed
        self._selected_song = next(
            (song for song in songs if song.pk == selected_pk),
            songs[0] if songs else None,
        )

        self.song_select._entity.options = [song.name for song in songs]
        self.song_select.write_config()
        if self._selected_song:
            self.song_select.select_option(self._selected_song.name)

    def _init_play_button(self):
        info = ButtonInfo(
            name=gettext("Play selected song"),
            device=self.device,
            unique_id=self.unique_id("play_selected_song"),
        )

        def on_press(client: Client, userdata, message: MQTTMessage):
            if message.payload.decode() == "PRESS" and self._selected_song:
                from carillon.models import Carillon

                carillon = Carillon.get_default()
                if not carillon:
                    return
                carillon.play(self._selected_song.midi, priority=self._priority)

        self.play_button = Button(self.settings_for(info), on_press)
        self.announce(self.play_button)

    def _init_stop_button(self):
        info = ButtonInfo(
            name=gettext("Stop"),
            device=self.device,
            unique_id=self.unique_id("stop_playing_song"),
        )

        def on_press(client: Client, userdata, message: MQTTMessage):
            if message.payload.decode() == "PRESS":
                from carillon.models import Carillon

                carillon = Carillon.get_default()
                if not carillon:
                    return
                carillon.stop()

        self.stop_button = Button(self.settings_for(info), on_press)
        self.announce(self.stop_button)

    def _init_priority_number(self):
        info = NumberInfo(
            name=gettext("Play priority"),
            device=self.device,
            unique_id=self.unique_id("play_priority"),
            min=-100,
            max=100,
            step=1,
        )

        def on_change(client: Client, userdata, message: MQTTMessage):
            try:
                priority = int(message.payload.decode())
                self.priority_number.set_value(priority)
                self._priority = priority
            except (ValueError, RuntimeError):  # Not a number or out of range
                pass

        self.priority_number = Number(self.settings_for(info), on_change, retain=True)
        self.announce(self.priority_number)
        self.priority_number.set_value(0)
