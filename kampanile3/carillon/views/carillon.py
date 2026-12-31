from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import BadRequest
from django.shortcuts import get_object_or_404
from django.urls import reverse, reverse_lazy
from django.utils.translation import gettext as _
from django.views.generic import DetailView, ListView
from django.views.generic.edit import CreateView, UpdateView

from ..forms import CarillonForm
from ..models import Carillon
from .json_view import json_view
from .protected_delete_view import ProtectedDeleteView


class CarillonListView(LoginRequiredMixin, ListView):
    model = Carillon

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update(
            {
                "title": _("Carillons"),
                "subtitle": _("The following carillons are configured in the system:"),
            }
        )
        return context


class CarillonDetailView(LoginRequiredMixin, DetailView):
    model = Carillon

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update(
            {
                "back_link": reverse("carillon:carillons:list"),
                "title": _("Carillon: %(name)s") % {"name": self.object.name},
            }
        )
        return context


class CarillonCreateView(LoginRequiredMixin, CreateView):
    model = Carillon
    form_class = CarillonForm
    template_name = "frontend/simple_form.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update(
            {
                "back_link": reverse("carillon:carillons:list"),
                "title": _("Create carillon"),
                "subtitle": _("Add a carillon to play notes on."),
            }
        )
        return context


class CarillonUpdateView(LoginRequiredMixin, UpdateView):
    model = Carillon
    form_class = CarillonForm
    template_name = "frontend/simple_form.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update(
            {
                "back_link": self.object.get_absolute_url(),
                "title": _("Modify carillon"),
                "subtitle": _("Modify the settings of the carillon: %(name)s")
                % {"name": self.object.name},
            }
        )
        return context


class CarillonDeleteView(ProtectedDeleteView):
    model = Carillon
    template_name = "frontend/confirm_delete.html"
    success_url = reverse_lazy("carillon:carillons:list")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update(
            {
                "back_link": reverse("carillon:carillons:list"),
                "title": _("Delete carillon"),
                "subtitle": _("Are you sure you want to delete carillon %(name)s?")
                % {"name": self.object.name},
            }
        )
        return context


def _midi_value(data, key):
    """Read a value from the data that has to be valid in a MIDI message."""
    try:
        value = int(data.get(key))
    except (TypeError, ValueError):
        value = None
    if value is None or not 0 <= value <= 127:
        raise BadRequest(f"{key.capitalize()} must be between 0 and 127")
    return value


@json_view
def hit_note_view(request, pk, data):
    """Simple view to hit a note on a specific carillon."""
    carillon = get_object_or_404(Carillon, pk=pk)
    note = _midi_value(data, "note")
    carillon.hit(note)
    return {"carillon_id": pk, "note": note}


@json_view
def stop_view(request, pk, data):
    """Simple view to stop the current song on a specific carillon."""
    get_object_or_404(Carillon, pk=pk).stop()
    return {"carillon_id": pk}


@json_view
def set_volume_view(request, pk, data):
    """Simple view to set the volume on a specific carillon."""
    carillon = get_object_or_404(Carillon, pk=pk)
    carillon.volume = _midi_value(data, "volume")
    carillon.save(update_fields=["volume"])
    return {"carillon_id": pk, "volume": carillon.volume}


@json_view
def set_default_view(request, pk, data):
    """Simple view to set a carillon as the default carillon."""
    carillon = get_object_or_404(Carillon, pk=pk)
    carillon.default = True
    carillon.save(update_fields=["default"])
    return {"carillon_id": pk}


@json_view
def toggle_active_view(request, pk, data):
    """Simple view to toggle the active state of a carillon."""
    carillon = get_object_or_404(Carillon, pk=pk)
    carillon.active = not carillon.active
    carillon.save(update_fields=["active"])
    return {"carillon_id": pk, "active": carillon.active}
