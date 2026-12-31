from crispy_forms.helper import FormHelper
from crispy_forms.layout import HTML, Div, Field, Layout, Submit
from django import forms
from django.urls import reverse
from django.utils.translation import gettext_lazy as _


class FormAction(Layout):
    def __init__(
        self, cancel_url=None, cancel_label=_("Cancel"), submit_label=_("Save")
    ):
        super().__init__(
            Div(
                Div(
                    HTML(
                        f"<a href='{cancel_url}' class='btn btn-outline-secondary w-100'>{cancel_label}</a>"
                    ),
                    css_class="col-5 col-sm-3 offset-sm-5",
                ),
                Div(
                    Submit("save", submit_label, css_class="w-100"),
                    css_class="col-6 offset-1 offset-sm-0 col-sm-4",
                ),
                css_class="row gx-2 mb-3",
            )
        )


class HorizontalModelForm(forms.ModelForm):
    """Shows all fields in their order, followed by buttons to cancel or save."""

    list_url: str
    """Name of the URL to return to if the creation is cancelled."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.helper = FormHelper()
        self.helper.form_class = "form-horizontal"
        self.helper.label_class = "col-sm-2"
        self.helper.field_class = "col-sm-10"
        self.helper.layout = Layout(
            *(Field(name) for name in self.fields),
            FormAction(cancel_url=self.get_cancel_url()),
        )

    def get_cancel_url(self) -> str:
        if self.instance.pk:
            return self.instance.get_absolute_url()
        return reverse(self.list_url)
