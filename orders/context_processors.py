from django.conf import settings

from .cart import Cart


def shop(request):
    return {'shop_name': settings.SHOP_NAME, 'cart_count': Cart(request.session).count}
