from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm
from django.contrib.auth.models import Group

from .signals import ADMIN_GROUP

User = get_user_model()


class StaffAuthenticationForm(AuthenticationForm):
    """Dashboard login. Only staff accounts may sign in here."""

    def confirm_login_allowed(self, user):
        super().confirm_login_allowed(user)
        if not user.is_staff:
            raise forms.ValidationError(self.error_messages['invalid_login'] % {'username': 'username'},
                                        code='invalid_login')


class AdministratorCreateForm(UserCreationForm):
    class Meta:
        model = User
        fields = ('username', 'email')

    def save(self, commit=True):
        user = super().save(commit=False)
        user.is_staff = True
        user.is_superuser = False
        if commit:
            user.save()
            user.groups.add(Group.objects.get(name=ADMIN_GROUP))
        return user
