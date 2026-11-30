"""Server-side access control for dashboard views (never rely on hidden buttons)."""
from functools import wraps

from django.conf import settings
from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied
from django.views.decorators.cache import never_cache


def dashboard_permission(*perms):
    """Require a logged-in, active staff user holding every listed permission.

    Anonymous -> redirect to login. Logged in without rights -> 403.
    Responses are never cached, so private pages are not shown after logout.
    """
    def decorator(view):
        @wraps(view)
        @never_cache
        def wrapped(request, *args, **kwargs):
            user = request.user
            if not user.is_authenticated:
                return redirect_to_login(request.get_full_path(), settings.LOGIN_URL)
            if not (user.is_active and user.is_staff and user.has_perms(perms)):
                raise PermissionDenied
            return view(request, *args, **kwargs)
        return wrapped
    return decorator
