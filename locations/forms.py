from django import forms

from accounts.forms import StyledFormMixin

from .models import Location


def _tidy(value):
    return " ".join(value.split())


class LocationForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = Location
        fields = ("city", "state", "country", "venue", "address")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._style()

    def clean_city(self):
        return _tidy(self.cleaned_data["city"])

    def clean_venue(self):
        return _tidy(self.cleaned_data["venue"])

    def clean(self):
        cleaned = super().clean()
        city, venue = cleaned.get("city"), cleaned.get("venue")
        if city and venue and Location.objects.filter(city__iexact=city, venue__iexact=venue).exclude(pk=self.instance.pk).exists():
            self.add_error("venue", "This venue is already listed for that city.")
        return cleaned
