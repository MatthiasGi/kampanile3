from django.contrib.auth.mixins import LoginRequiredMixin
from django.db.models import ProtectedError, RestrictedError
from django.utils.translation import gettext as _
from django.views.generic.edit import DeleteView


class ProtectedDeleteView(LoginRequiredMixin, DeleteView):
    """Explains why an object that is still in use can't be deleted."""

    def form_valid(self, form):
        try:
            return super().form_valid(form)
        except (ProtectedError, RestrictedError) as e:
            names = ", ".join(sorted(str(obj) for obj in e.args[1]))
            form.add_error(
                None,
                _("Deletion is not possible, still used by: %(names)s")
                % {"names": names},
            )
            return self.form_invalid(form)
