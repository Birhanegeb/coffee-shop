import time

from django.conf import settings
from django.contrib.auth import logout

LAST_ACTIVITY_KEY = 'staff_last_activity'


class StaffSessionMiddleware:
    """Idle timeout for staff accounts only. Customers (anonymous carts) are not affected."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = getattr(request, 'user', None)
        if user is not None and user.is_authenticated and user.is_staff:
            now = int(time.time())
            last = request.session.get(LAST_ACTIVITY_KEY)
            if last is not None and now - last > settings.STAFF_IDLE_TIMEOUT_SECONDS:
                logout(request)  # request.user becomes anonymous; protected views then ask to log in
            else:
                request.session[LAST_ACTIVITY_KEY] = now
        return self.get_response(request)
