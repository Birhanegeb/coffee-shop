from django.db.models import F

from inventory.models import Inventory


def low_stock(request):
    """Low-stock notifications shown on every dashboard page."""
    user = getattr(request, 'user', None)
    if request.path.startswith('/dashboard/') and user is not None and user.is_authenticated and user.is_staff:
        items = Inventory.objects.select_related('ingredient').filter(
            quantity__lte=F('min_threshold')).order_by('ingredient__name')
        return {'low_stock_items': list(items)}
    return {}
