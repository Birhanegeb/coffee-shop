from django.db.models import Q

ADMIN_GROUP = 'Administrators'


def ensure_roles(sender, using='default', **kwargs):
    """Create/refresh the 'Administrators' group after every migrate (code is the source of truth)."""
    from django.apps import apps
    from django.contrib.auth.management import create_permissions
    from django.contrib.auth.models import Group, Permission

    for label in ('products', 'inventory', 'orders', 'auth'):
        create_permissions(apps.get_app_config(label), verbosity=0, using=using)

    wanted = (
        Q(content_type__app_label='products')
        | Q(content_type__app_label='inventory', codename__startswith='view_')
        | Q(content_type__app_label='inventory', codename='change_inventory')
        | Q(content_type__app_label='orders', codename__startswith='view_')
        | Q(content_type__app_label='auth', codename__in=['view_user', 'add_user', 'change_user'])
    )
    group, _ = Group.objects.using(using).get_or_create(name=ADMIN_GROUP)
    group.permissions.set(Permission.objects.using(using).filter(wanted))


def close_staff_session_with_browser(sender, request, user, **kwargs):
    """Staff sessions end when the browser closes (customers' carts are unaffected)."""
    if request is not None and user.is_staff:
        request.session.set_expiry(0)
