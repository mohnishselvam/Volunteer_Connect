from django import forms
from django.utils import timezone

from accounts.forms import StyledFormMixin

from .models import Event

DT_FORMAT = "%Y-%m-%dT%H:%M"


def use_datetime_local(form, *names):
    """Render as a browser date-time picker and accept its format."""
    for name in names:
        form.fields[name].widget = forms.DateTimeInput(attrs={"type": "datetime-local"}, format=DT_FORMAT)
        form.fields[name].input_formats = [DT_FORMAT]


class EventForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = Event
        fields = ("title", "description", "location", "start_datetime", "end_datetime", "withdrawal_cutoff_hours")
        labels = {
            "start_datetime": "Starts",
            "end_datetime": "Ends",
            "withdrawal_cutoff_hours": "Withdrawal deadline (hours before a shift)",
        }
        widgets = {"description": forms.Textarea(attrs={"rows": 4})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        use_datetime_local(self, "start_datetime", "end_datetime")
        self.fields["location"].empty_label = "Choose a location"
        self._style()

    def clean_start_datetime(self):
        start = self.cleaned_data["start_datetime"]
        # New events must start in the future; existing events keep their original start.
        if not self.instance.pk and start <= timezone.now():
            raise forms.ValidationError("Choose a start time in the future.")
        return start
