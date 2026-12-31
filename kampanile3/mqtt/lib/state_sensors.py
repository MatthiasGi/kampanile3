"""General sensors representing the state of the default carillon."""

from carillon.models import Carillon
from carillon.signals import carillon_play, carillon_stop
from django.db.models.signals import post_save
from django.utils.translation import gettext
from ha_mqtt_discoverable.sensors import (
    BinarySensor,
    BinarySensorInfo,
    Number,
    NumberInfo,
    Switch,
    SwitchInfo,
)
from paho.mqtt.client import Client, MQTTMessage

from .module import Module


class StateSensors(Module):
    def init_sensors(self):
        self._init_playing_sensor()
        self._init_active_switch()
        self._init_volume_number()

    def _init_playing_sensor(self):
        info = BinarySensorInfo(
            name=gettext("Playing"),
            device_class="running",
            device=self.device,
            unique_id=self.unique_id("playing"),
        )

        self.playing_sensor = BinarySensor(self.settings_for(info), retain=True)
        self.announce(self.playing_sensor)
        self.playing_sensor.off()

        def update_sensor(state, **kwargs):
            if kwargs.get("carillon").default:
                self.playing_sensor.on() if state else self.playing_sensor.off()

        # Django only keeps weak references by default, the receivers would be
        # lost immediately.
        carillon_play.connect(
            lambda **kwargs: update_sensor(True, **kwargs), weak=False
        )
        carillon_stop.connect(
            lambda **kwargs: update_sensor(False, **kwargs), weak=False
        )

    def _init_active_switch(self):
        info = SwitchInfo(
            name=gettext("Active"),
            device=self.device,
            unique_id=self.unique_id("active"),
        )

        def publish_state(**kwargs):
            carillon = Carillon.get_default()
            if carillon and carillon.active:
                self.active_switch.on()
            else:
                self.active_switch.off()

        def on_change(client: Client, userdata, message: MQTTMessage):
            payload = message.payload.decode().lower()
            active = payload in ("1", "true", "on", "yes")

            carillon = Carillon.get_default()
            if not carillon:
                return
            carillon.active = active
            carillon.save(update_fields=["active"])
            publish_state()

        self.active_switch = Switch(self.settings_for(info), on_change, retain=True)
        self.announce(self.active_switch)
        publish_state()

        post_save.connect(publish_state, sender=Carillon, weak=False)

    def _init_volume_number(self):
        info = NumberInfo(
            name=gettext("Volume"),
            device=self.device,
            unique_id=self.unique_id("volume"),
            min=0,
            max=127,
            step=1,
        )

        def on_change(client: Client, userdata, message: MQTTMessage):
            try:
                volume = int(message.payload.decode())
            except ValueError:
                return
            carillon = Carillon.get_default()
            if not carillon or not 0 <= volume <= 127:
                return
            carillon.volume = volume
            carillon.save(update_fields=["volume"])
            self.volume_number.set_value(volume)

        def publish_state(**kwargs):
            carillon = Carillon.get_default()
            if not carillon:
                return
            self.volume_number.set_value(carillon.volume)

        self.volume_number = Number(self.settings_for(info), on_change, retain=True)
        self.announce(self.volume_number)
        publish_state()

        post_save.connect(publish_state, sender=Carillon, weak=False)
