from django import forms
from django.contrib.auth import get_user_model, password_validation
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm

from .models import Role

User = get_user_model()


class StyledFormMixin:
    """Adds the theme's input class to every widget."""

    def _style(self):
        for field in self.fields.values():
            css = "check" if isinstance(field.widget, forms.CheckboxInput) else "input"
            field.widget.attrs["class"] = (field.widget.attrs.get("class", "") + " " + css).strip()


def _unique_email(value, exclude_pk=None):
    value = value.strip().lower()
    clash = User.objects.filter(email__iexact=value)
    if exclude_pk:
        clash = clash.exclude(pk=exclude_pk)
    if clash.exists():
        raise forms.ValidationError("An account with this email already exists.")
    return value


class LoginForm(StyledFormMixin, AuthenticationForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._style()
        self.fields["username"].widget.attrs.update({"autofocus": True, "autocomplete": "username"})


class RegistrationForm(StyledFormMixin, UserCreationForm):
    """Public sign-up. The role is never read from the request: everyone starts as a Volunteer."""

    class Meta:
        model = User
        fields = ("username", "first_name", "last_name", "email")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["email"].required = True
        self.fields["first_name"].required = True
        self._style()

    def clean_email(self):
        return _unique_email(self.cleaned_data["email"])

    def save(self, commit=True):
        user = super().save(commit=False)
        user.role = Role.VOLUNTEER
        if commit:
            user.save()
        return user


class AdminUserForm(StyledFormMixin, forms.ModelForm):
    """Used by administrators to edit accounts, assign roles and (de)activate users."""

    class Meta:
        model = User
        fields = ("username", "first_name", "last_name", "email", "role", "is_active")

    def __init__(self, *args, acting_user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.acting_user = acting_user
        self.fields["email"].required = True
        self._style()

    def clean_email(self):
        return _unique_email(self.cleaned_data["email"], exclude_pk=self.instance.pk)

    def clean(self):
        cleaned = super().clean()
        # An administrator cannot lock themselves out or remove their own admin rights.
        if self.instance.pk and self.acting_user and self.instance.pk == self.acting_user.pk:
            if cleaned.get("role") != Role.ADMIN:
                self.add_error("role", "You cannot change your own role. Ask another administrator.")
            if cleaned.get("is_active") is False:
                self.add_error("is_active", "You cannot deactivate your own account.")
        return cleaned


class AdminUserCreateForm(AdminUserForm):
    password1 = forms.CharField(label="Password", strip=False, widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}))
    password2 = forms.CharField(label="Confirm password", strip=False, widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}))

    field_order = ["username", "first_name", "last_name", "email", "role", "password1", "password2", "is_active"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["is_active"].initial = True

    def clean(self):
        cleaned = super().clean()
        p1, p2 = cleaned.get("password1"), cleaned.get("password2")
        if p1 and p2 and p1 != p2:
            self.add_error("password2", "The two passwords do not match.")
        elif p1:
            candidate = User(username=cleaned.get("username", ""), email=cleaned.get("email", ""))
            try:
                password_validation.validate_password(p1, candidate)
            except forms.ValidationError as exc:
                self.add_error("password1", exc)
        return cleaned

    def save(self, commit=True):
        user = super().save(commit=False)
        user.set_password(self.cleaned_data["password1"])
        if commit:
            user.save()
        return user
