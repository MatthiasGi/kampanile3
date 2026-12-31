import json
from unittest.mock import MagicMock, patch

from carillon.models import Carillon, Song
from carillon.signals import carillon_play, carillon_stop
from django.db.models.signals import post_delete, post_save
from django.dispatch import Signal
from django.test import SimpleTestCase, TestCase, override_settings
from gpio.models import Input
from gpio.signals import input_triggered
from ha_mqtt_discoverable import DeviceInfo, Settings

from .lib import Jukebox, StateSensors, init_mqtt_thread
from .lib.gpio import GPIO


class FakeClient(MagicMock):
    """Records all published messages instead of sending them to a broker."""

    messages: list[tuple[str, str, bool]] = []

    def __init__(self, *args, **kwargs):
        super().__init__()
        self.on_connect = None
        self.connect.return_value = 0
        self.subscribe.return_value = (0, 1)
        self.publish.side_effect = self._publish

    def _get_child_mock(self, **kwargs):
        return MagicMock(**kwargs)

    def _publish(self, topic, payload, retain=False):
        self.messages.append((topic, payload, retain))
        return MagicMock(rc=0)


# DEBUG keeps signal receivers alive that would be lost in production
@override_settings(DEBUG=False)
class MqttTestCase(TestCase):
    signals: list[Signal] = [
        carillon_play,
        carillon_stop,
        input_triggered,
        post_delete,
        post_save,
    ]

    def setUp(self):
        FakeClient.messages = []
        patcher = patch("ha_mqtt_discoverable.mqtt.Client", FakeClient)
        patcher.start()
        self.addCleanup(patcher.stop)

        for signal in self.signals:
            self.addCleanup(self._restore, signal, list(signal.receivers))

        # Neither MIDI ports nor GPIO pins are needed here
        for target in (
            "carillon.models.carillon.Carillon.send_volume_message",
            "gpio.lib.load_inputs",
        ):
            mock = patch(target)
            mock.start()
            self.addCleanup(mock.stop)

        self.device = DeviceInfo(name="Kampanile", identifiers="kampanile")
        self.mqtt_settings = Settings.MQTT(host="localhost")

    @staticmethod
    def _restore(signal, receivers):
        signal.receivers = receivers
        signal.sender_receivers_cache.clear()

    def create(self, module):
        return module(self.device, self.mqtt_settings)

    def connect(self, entity, is_failure):
        client = entity.mqtt_client
        client.on_connect(client, None, None, MagicMock(is_failure=is_failure), None)

    def last(self, entity, topic="state_topic"):
        messages = [m for m in FakeClient.messages if m[0] == getattr(entity, topic)]
        return messages[-1] if messages else None

    def config(self, entity):
        return json.loads(self.last(entity, "config_topic")[1])


class StateSensorsTestCase(MqttTestCase):
    def setUp(self):
        super().setUp()
        self.carillon = Carillon.objects.create(name="Test", default=True, volume=50)
        self.sensors = self.create(StateSensors)

    def test_unique_ids_are_prefixed(self):
        for entity, name in (
            (self.sensors.playing_sensor, "playing"),
            (self.sensors.active_switch, "active"),
            (self.sensors.volume_number, "volume"),
        ):
            self.assertEqual(self.config(entity)["unique_id"], f"kampanile_{name}")

    def test_availability(self):
        entity = self.sensors.volume_number
        topic = entity.availability_topic
        self.assertEqual(self.config(entity)["availability_topic"], topic)
        entity.mqtt_client.will_set.assert_called_once_with(
            topic, "offline", retain=True
        )
        self.assertEqual(
            self.last(entity, "availability_topic"), (topic, "online", True)
        )

    def test_availability_after_reconnect(self):
        entity = self.sensors.volume_number
        entity.mqtt_client.subscribe.reset_mock()
        FakeClient.messages.clear()
        self.connect(entity, is_failure=False)
        self.assertEqual(self.last(entity, "availability_topic")[1], "online")
        self.assertEqual(self.config(entity)["unique_id"], "kampanile_volume")
        self.assertEqual(self.last(entity)[1:], (50, True))
        entity.mqtt_client.subscribe.assert_called_once()

    def test_refused_connection(self):
        entity = self.sensors.volume_number
        entity.mqtt_client.subscribe.reset_mock()
        FakeClient.messages.clear()
        with self.assertLogs("mqtt.lib.module", "ERROR"):
            self.connect(entity, is_failure=True)
        self.assertEqual(FakeClient.messages, [])
        entity.mqtt_client.subscribe.assert_not_called()

    def test_changes_are_published(self):
        self.carillon.volume = 80
        self.carillon.active = False
        self.carillon.save()
        self.assertEqual(self.last(self.sensors.volume_number)[1:], (80, True))
        self.assertEqual(self.last(self.sensors.active_switch)[1:], ("OFF", True))

    def test_invalid_volume_is_ignored(self):
        client = self.sensors.volume_number.mqtt_client
        on_change = client.message_callback_add.call_args.args[1]
        for payload, expected in (("200", 50), ("-1", 50), ("a", 50), ("60", 60)):
            on_change(None, None, MagicMock(payload=payload.encode()))
            self.carillon.refresh_from_db()
            self.assertEqual(self.carillon.volume, expected)

    def test_simultaneous_changes_are_kept(self):
        stale = Carillon.objects.get()
        Carillon.objects.update(active=False)
        client = self.sensors.volume_number.mqtt_client
        on_change = client.message_callback_add.call_args.args[1]
        with patch.object(Carillon, "get_default", return_value=stale):
            on_change(None, None, MagicMock(payload=b"60"))
        self.carillon.refresh_from_db()
        self.assertEqual((self.carillon.active, self.carillon.volume), (False, 60))

    def test_playing(self):
        carillon_play.send(sender=Carillon, carillon=self.carillon, priority=0)
        self.assertEqual(self.last(self.sensors.playing_sensor)[1], "on")
        carillon_stop.send(sender=Carillon, carillon=self.carillon)
        self.assertEqual(self.last(self.sensors.playing_sensor)[1], "off")


class JukeboxTestCase(MqttTestCase):
    def setUp(self):
        super().setUp()
        self.first = Song.objects.create(name="First", slug="first")
        self.second = Song.objects.create(name="Second", slug="second")
        self.jukebox = self.create(Jukebox)
        self.select = self.jukebox.song_select

    def choose(self, name):
        callback = self.select.mqtt_client.message_callback_add.call_args.args[1]
        callback(None, None, MagicMock(payload=name.encode()))

    def test_selection_is_kept(self):
        self.choose("Second")
        Song.objects.create(name="Third", slug="third")
        self.assertEqual(
            self.config(self.select)["options"], ["First", "Second", "Third"]
        )
        self.first.delete()
        self.assertEqual(self.jukebox._selected_song, self.second)
        self.assertEqual(self.last(self.select)[1], "Second")

    def test_selected_song_is_renamed(self):
        self.choose("Second")
        self.second.name = "Renamed"
        self.second.save()
        self.assertEqual(self.jukebox._selected_song.name, "Renamed")
        self.assertEqual(self.last(self.select)[1], "Renamed")

    def test_selected_song_is_deleted(self):
        self.choose("Second")
        self.second.delete()
        self.assertEqual(self.jukebox._selected_song, self.first)
        self.assertEqual(self.last(self.select)[1], "First")
        self.first.delete()
        self.assertIsNone(self.jukebox._selected_song)
        self.assertEqual(self.config(self.select)["options"], [])


class GPIOTestCase(MqttTestCase):
    def setUp(self):
        super().setUp()
        self.input = Input.objects.create(
            name="Bell", event_class=Input.EventClass.DOORBELL
        )
        self.gpio = self.create(GPIO)
        self.event = self.gpio._events[self.input.pk]

    def test_config(self):
        config = self.config(self.event)
        self.assertEqual(self.event.config_topic.split("/")[1], "event")
        self.assertEqual(config["name"], "Bell")
        self.assertEqual(config["device_class"], "doorbell")
        self.assertEqual(config["event_types"], ["ring"])
        self.assertEqual(config["unique_id"], f"kampanile_gpio_{self.input.pk}")

    def test_trigger(self):
        for _ in range(2):
            FakeClient.messages.clear()
            input_triggered.send(sender=Input, input=self.input)
            topic, payload, retain = self.last(self.event)
            self.assertEqual(json.loads(payload), {"event_type": "ring"})
            self.assertFalse(retain)

    def test_save_without_broker(self):
        with (
            patch(
                "ha_mqtt_discoverable.Discoverable._connect_client",
                side_effect=ConnectionRefusedError,
            ),
            self.assertLogs("mqtt.lib.gpio", "ERROR"),
        ):
            input = Input.objects.create(name="New")
        self.assertNotIn(input.pk, self.gpio._events)
        input.save()
        self.assertIn(input.pk, self.gpio._events)

    def test_button(self):
        self.input.event_class = Input.EventClass.BUTTON
        self.input.save()
        self.assertEqual(self.config(self.event)["event_types"], ["press"])
        input_triggered.send(sender=Input, input=self.input)
        self.assertEqual(json.loads(self.last(self.event)[1]), {"event_type": "press"})

    def test_rename(self):
        self.input.name = "Front door"
        self.input.save()
        self.assertIs(self.gpio._events[self.input.pk], self.event)
        self.assertEqual(self.config(self.event)["name"], "Front door")

    def test_deactivate(self):
        self.input.active = False
        self.input.save()
        self.assertEqual(self.gpio._events, {})
        self.assertEqual(self.last(self.event, "config_topic")[1:], ("", True))


class ConnectTestCase(SimpleTestCase):
    @patch("mqtt.lib.Thread")
    @patch("mqtt.lib.time.sleep")
    @patch("mqtt.lib.init_mqtt", side_effect=[ConnectionRefusedError, None])
    def test_retry_until_broker_is_reachable(self, init_mqtt, sleep, thread):
        init_mqtt_thread()
        with self.assertLogs("mqtt.lib", "WARNING"):
            thread.call_args.kwargs["target"]()
        self.assertEqual(init_mqtt.call_count, 2)
        sleep.assert_called_once()
