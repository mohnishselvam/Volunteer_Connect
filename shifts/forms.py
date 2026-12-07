from django import forms
from django.contrib.auth import get_user_model

from accounts.forms import StyledFormMixin
from accounts.models import Role
from events.forms import use_datetime_local

from .models import Shift, Zone

User = get_user_model()


class LeadChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, user):
        return f"{user} ({user.username})"


class ZoneForm(StyledFormMixin, forms.ModelForm):
    assigned_zone_lead = LeadChoiceField(
        queryset=User.objects.none(), required=False, empty_label="No zone lead yet", label="Zone lead"
    )

    class Meta:
        model = Zone
        fields = ("name", "description", "assigned_zone_lead")

    def __init__(self, *args, event, **kwargs):
        super().__init__(*args, **kwargs)
        self.event = event
        self.instance.event = event
        self.fields["assigned_zone_lead"].queryset = User.objects.filter(role=Role.ZONE_LEAD, is_active=True)
        self._style()

    def clean_name(self):
        name = " ".join(self.cleaned_data["name"].split())
        clash = Zone.objects.filter(event=self.event, name__iexact=name).exclude(pk=self.instance.pk)
        if clash.exists():
            raise forms.ValidationError("This event already has a zone with that name.")
        return name


class ShiftForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = Shift
        fields = ("title", "description", "zone", "start_datetime", "end_datetime", "capacity", "withdrawal_cutoff_hours")
        labels = {
            "start_datetime": "Starts",
            "end_datetime": "Ends",
            "withdrawal_cutoff_hours": "Withdrawal deadline for this shift (hours before it starts)",
        }

    def __init__(self, *args, event, **kwargs):
        super().__init__(*args, **kwargs)
        self.instance.event = event  # set before validation so the model can check the event's window
        use_datetime_local(self, "start_datetime", "end_datetime")
        self.fields["zone"].queryset = event.zones.all()
        self.fields["zone"].empty_label = "No zone"
        self.fields["withdrawal_cutoff_hours"].help_text = f"Leave empty to use the event's deadline ({event.withdrawal_cutoff_hours} hours)."
        self._style()
