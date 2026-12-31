import io
import tempfile
import time
from threading import Barrier, Event, Thread
from unittest.mock import MagicMock, patch

import mido
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from mido import Message, MetaMessage

from .forms import CarillonForm, SongForm
from .models import Carillon, Rule, Song, Striker
from .models.carillon import CARILLON_SINGLETON_DATA
from .signals import carillon_play, carillon_stop


def midi_file(*tracks, name="song.mid"):
    """Create an uploadable MIDI file, 480 ticks are half a second."""
    midi = mido.MidiFile(ticks_per_beat=480)
    midi.tracks.extend(mido.MidiTrack(track) for track in tracks)
    buffer = io.BytesIO()
    midi.save(file=buffer)
    return ContentFile(buffer.getvalue(), name=name)


class CarillonTestCase(TestCase):
    """Replaces the MIDI output and stores uploads in a temporary folder."""

    def setUp(self):
        media = tempfile.TemporaryDirectory()
        self.addCleanup(media.cleanup)
        settings = override_settings(MEDIA_ROOT=media.name)
        settings.enable()
        self.addCleanup(settings.disable)

        patcher = patch("mido.open_output", side_effect=self.open_output)
        self.open_output_mock = patcher.start()
        self.addCleanup(patcher.stop)

        CARILLON_SINGLETON_DATA.clear()
        self.carillon = Carillon.objects.create(name="Carillon", port_name="A")
        self.addCleanup(self.carillon.stop)

    @staticmethod
    def open_output(name=None):
        port = MagicMock(closed=False)
        port.name = name
        port.close.side_effect = lambda: setattr(port, "closed", True)
        return port

    def create_song(self, *tracks, **kwargs):
        return Song.objects.create(
            name="Song", slug="song", file=midi_file(*tracks), **kwargs
        )


class PlayTestCase(CarillonTestCase):
    LONG = [Message("note_on", note=60, time=30)]
    SHORT = [Message("note_on", note=60)]

    def test_priority(self):
        self.assertTrue(self.carillon.play(self.LONG, priority=1))
        self.assertFalse(self.carillon.play(self.SHORT, priority=0))
        self.assertFalse(self.carillon.play(self.SHORT, priority=1))
        self.assertTrue(self.carillon.play(self.SHORT, priority=2))

    def test_stop_does_not_wait_for_next_note(self):
        self.carillon.play(self.LONG)
        start = time.monotonic()
        self.carillon.stop()
        self.assertLess(time.monotonic() - start, 5)
        self.assertTrue(self.carillon.play(self.SHORT))

    def test_inactive(self):
        self.carillon.active = False
        self.open_output_mock.side_effect = OSError("unknown port")
        CARILLON_SINGLETON_DATA.clear()
        self.assertFalse(self.carillon.play(self.SHORT))

    def test_deactivating_stops_song(self):
        self.carillon.play(self.LONG)
        self.carillon.active = False
        self.carillon.save()
        self.assertFalse(self.carillon._singleton_data.thread.is_alive())

    def test_only_one_song_at_once(self):
        results = []
        barrier = Barrier(2)

        def slow_event():
            time.sleep(0.05)  # Between checking for a song and starting one
            return Event()

        def play():
            barrier.wait()
            results.append(self.carillon.play(self.LONG))

        threads = [Thread(target=play) for _ in range(2)]
        with patch("carillon.models.carillon.Event", slow_event):
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
        self.assertCountEqual(results, [True, False])

    def test_signals(self):
        events = []

        def on_play(**kwargs):
            events.append("play")

        def on_stop(**kwargs):
            events.append("stop")

        for signal, receiver in ((carillon_play, on_play), (carillon_stop, on_stop)):
            signal.connect(receiver)
            self.addCleanup(signal.disconnect, receiver)

        self.carillon.play(self.SHORT)
        self.carillon._singleton_data.thread.join()
        self.assertEqual(events, ["play", "stop"])

        events.clear()
        with (
            patch.object(Carillon, "hit", side_effect=RuntimeError),
            self.assertLogs("carillon.models.carillon", "ERROR"),
        ):
            self.carillon.play(self.SHORT)
            self.carillon._singleton_data.thread.join()
        self.assertEqual(events, ["play", "stop"])

    def test_default(self):
        self.carillon.default = True
        self.carillon.save()
        stale = Carillon.objects.get()
        # Never without a default, as other threads might need it
        with self.assertNumQueries(2):
            self.carillon.save()
        other = Carillon.objects.create(name="Other", default=True)
        stale.volume = 5
        stale.save(update_fields=["volume"])
        self.assertEqual(Carillon.get_default(), other)
        self.assertEqual(Carillon.objects.filter(default=True).count(), 1)

    def test_change_port(self):
        old = self.carillon.port
        self.carillon.port_name = "B"
        self.carillon.save()
        self.assertTrue(old.closed)
        self.assertEqual(self.carillon.port.name, "B")

    def test_save_without_port(self):
        self.open_output_mock.side_effect = OSError("unknown port")
        with self.assertLogs("carillon.models.carillon", "ERROR"):
            Carillon.objects.create(name="Offline", port_name="C")


class SongTestCase(CarillonTestCase):
    TEMPO = [MetaMessage("set_tempo", tempo=500000)]
    NOTES = [
        Message("note_on", note=60),
        Message("control_change", control=1, value=1, time=480),
        Message("note_on", note=62, time=480),
    ]

    def notes(self, song):
        return [(msg.note, round(msg.time, 3)) for msg in song.midi]

    def test_all_tracks_and_pauses(self):
        song = self.create_song(self.TEMPO, self.NOTES)
        self.assertEqual(self.notes(song), [(60, 0), (62, 1)])

    def test_transpose_and_tempo(self):
        song = self.create_song(self.NOTES, transpose=-12, tempo_multiplier=2)
        self.assertEqual(self.notes(song), [(48, 0), (50, 0.5)])

    def test_default_tempo(self):
        self.assertEqual(self.create_song(self.NOTES).bpm(), 120)

    def form_errors(self, file, **kwargs):
        data = {"name": "x", "slug": "x", "transpose": 0, "tempo_multiplier": 1}
        return set(SongForm(data | kwargs, {"file": file}).errors)

    def test_form(self):
        file = midi_file(self.TEMPO, self.NOTES)
        self.assertEqual(self.form_errors(file), set())
        self.assertEqual(self.form_errors(file, transpose=66), {"transpose"})
        self.assertEqual(
            self.form_errors(file, tempo_multiplier=0), {"tempo_multiplier"}
        )
        for broken in (ContentFile(b"text", name="a.txt"), midi_file(self.TEMPO)):
            self.assertEqual(self.form_errors(broken), {"file"})

    def test_uploaded_file_is_complete(self):
        data = {"name": "x", "slug": "x", "transpose": 0, "tempo_multiplier": 1}
        form = SongForm(data, {"file": midi_file(self.NOTES)})
        self.assertEqual(len(form.save().midi), 2)
        # The file is kept if it isn't uploaded again
        form = SongForm(data, {}, instance=Song.objects.get())
        self.assertEqual(len(form.save().midi), 2)


class StrikerTestCase(CarillonTestCase):
    def create_striker(self, song, **kwargs):
        striker = Striker.objects.create(
            name="Striker", check_type=Striker.CheckType.EVERY_MINUTE, **kwargs
        )
        Rule.objects.create(name="Rule", striker=striker, song=song)
        return striker

    def test_broken_striker_does_not_silence_others(self):
        song = self.create_song(SongTestCase.NOTES)
        broken = Song.objects.create(name="Broken", slug="broken", file="missing.mid")
        self.create_striker(broken, carillon=self.carillon, priority=1)
        self.create_striker(song, carillon=self.carillon)
        with (
            patch.object(Carillon, "play") as play,
            self.assertLogs("carillon.models.striker", "ERROR"),
        ):
            Striker.run_checks()
        play.assert_called_once()

    def test_broken_rule_does_not_silence_others(self):
        striker = self.create_striker(
            self.create_song(SongTestCase.NOTES), carillon=self.carillon
        )
        condition = {"type": "event_rank", "comparator": "eq", "rank": "FEAST"}
        Rule.objects.create(
            name="Feast", striker=striker, priority=1, condition=condition
        )
        with (
            patch("directorium.Directorium.get", side_effect=OSError("offline")),
            patch.object(Carillon, "play") as play,
            self.assertLogs("carillon.models.striker", "ERROR"),
        ):
            striker.check_rules()
        play.assert_called_once()

    def test_without_carillon(self):
        self.create_striker(self.create_song(SongTestCase.NOTES)).check_rules()

    def test_cancel_following(self):
        striker = self.create_striker(
            self.create_song(SongTestCase.NOTES), carillon=self.carillon
        )
        Rule.objects.create(
            name="Silence", striker=striker, priority=1, cancel_following=True
        )
        with patch.object(Carillon, "play") as play:
            striker.check_rules()
        play.assert_not_called()

    def test_rule_validation(self):
        striker = Striker.objects.create(name="Striker", carillon=self.carillon)
        rule = Rule(name="Rule", striker=striker)
        rule.condition = {"type": "minute", "minute": 30}
        rule.full_clean()
        for condition in (
            {"type": "invalid"},
            [1],
            {"type": "event_rank", "comparator": "eq", "rank": 5},
        ):
            rule.condition = condition
            self.assertRaises(ValidationError, rule.full_clean)


class ViewTestCase(CarillonTestCase):
    def setUp(self):
        super().setUp()
        self.user = User.objects.create_user("user")
        self.client.force_login(self.user)

    def post(self, name, pk, client=None, **data):
        return (client or self.client).post(
            reverse(f"carillon:{name}", args=[pk]), data, "application/json"
        )

    def test_index_without_default(self):
        response = self.client.get(reverse("frontend:index"))
        self.assertContains(response, "const defaultCarillon = 0")

    def test_pages(self):
        song = self.create_song(SongTestCase.NOTES)
        striker = Striker.objects.create(name="Striker", carillon=self.carillon)
        for name, *args in (
            ("carillons:detail", self.carillon.pk),
            ("carillons:add",),
            ("songs:detail", song.pk),
            ("songs:add",),
            ("strikers:add",),
            ("strikers:add_rule", striker.pk),
        ):
            with self.subTest(name=name):
                response = self.client.get(reverse(f"carillon:{name}", args=args))
                self.assertEqual(response.status_code, 200)

    def test_delete(self):
        song = self.create_song(SongTestCase.NOTES)
        striker = Striker.objects.create(name="Used striker", carillon=self.carillon)
        rule = Rule.objects.create(name="Used rule", striker=striker, song=song)
        song_url = reverse("carillon:songs:delete", args=[song.pk])
        carillon_url = reverse("carillon:carillons:delete", args=[self.carillon.pk])
        self.assertContains(self.client.post(song_url), rule.name)
        self.assertContains(self.client.post(carillon_url), striker.name)
        striker.delete()
        self.assertEqual(self.client.post(song_url).status_code, 302)
        self.assertEqual(self.client.post(carillon_url).status_code, 302)
        self.assertFalse(Song.objects.exists() or Carillon.objects.exists())

    def test_login_redirect(self):
        self.user.set_password("password")
        self.user.save()
        data = {"username": "user", "password": "password"}
        response = Client().post(reverse("login"), data)
        self.assertRedirects(response, "/", fetch_redirect_response=False)

    def test_volume(self):
        response = self.post("carillons:set_volume", self.carillon.pk, volume="50")
        self.assertEqual(response.json()["volume"], 50)
        for data in ({}, {"volume": 128}, {"volume": "a"}):
            response = self.post("carillons:set_volume", self.carillon.pk, **data)
            self.assertEqual(response.status_code, 400)
        self.carillon.refresh_from_db()
        self.assertEqual(self.carillon.volume, 50)

    def test_errors(self):
        self.assertEqual(self.post("carillons:stop", 0).status_code, 404)
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.user)
        response = self.post("carillons:stop", self.carillon.pk, client)
        self.assertEqual(response.status_code, 403)
        response = self.post("carillons:stop", self.carillon.pk, Client())
        self.assertEqual(response.status_code, 302)

    def test_refused_play_has_a_reason(self):
        song = self.create_song(SongTestCase.NOTES)
        Carillon.objects.update(active=False)
        data = self.post("songs:play", song.pk, carillon_id=self.carillon.pk).json()
        self.assertFalse(data["success"])
        self.assertTrue(data["error"])

    @patch("mido.get_output_names", side_effect=RuntimeError)
    def test_form_without_midi(self, _):
        with self.assertLogs("carillon.forms", "ERROR"):
            response = self.client.get(reverse("carillon:carillons:add"))
        self.assertEqual(response.status_code, 200)

    @patch("mido.get_output_names", return_value=["B"])
    def test_form_keeps_unavailable_port(self, _):
        form = CarillonForm(instance=self.carillon)
        self.assertInHTML(
            '<option value="A" selected>A</option>', str(form["port_name"])
        )
        data = {"name": "x", "port_name": "A", "volume": 1}
        self.assertTrue(CarillonForm(data, instance=self.carillon).is_valid())
