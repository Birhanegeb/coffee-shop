from django.contrib import messages
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from inventory import services as inventory_services
from products.models import ProductVariant

from . import services
from .cart import Cart
from .models import Order, Payment

PLACED_ORDERS_KEY = 'placed_orders'


def _wants_json(request):
    return request.headers.get('x-requested-with') == 'XMLHttpRequest'


def _int(value, default=None):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


@require_POST
def cart_add(request):
    cart = Cart(request.session)
    variant_id = _int(request.POST.get('variant_id'))
    quantity = max(1, _int(request.POST.get('quantity'), 1) or 1)

    def fail(message, status=400):
        if _wants_json(request):
            return JsonResponse({'ok': False, 'message': message, 'count': cart.count}, status=status)
        messages.error(request, message)
        return redirect(request.META.get('HTTP_REFERER') or 'products:menu')

    if variant_id is None:
        return fail('Please select a size.')
    variant = (ProductVariant.objects.select_related('product').prefetch_related('recipe')
               .filter(pk=variant_id, is_enabled=True, product__is_active=True,
                       product__is_available=True).first())
    if variant is None:
        return fail('That drink is not available.')
    wanted = cart.quantity_of(variant.pk) + quantity
    if not inventory_services.variant_is_orderable(variant, inventory_services.get_stock_map(), wanted):
        return fail(f'Sorry, {variant.label} is sold out.' if wanted == 1
                    else f'Sorry, we cannot make {wanted} of {variant.label} right now.')
    cart.add(variant.pk, quantity)
    message = f'Added {variant.label} to your cart.'
    if _wants_json(request):
        return JsonResponse({'ok': True, 'message': message, 'count': cart.count})
    messages.success(request, message)
    return redirect(request.META.get('HTTP_REFERER') or 'orders:cart')


@require_POST
def cart_update(request):
    cart = Cart(request.session)
    variant_id = _int(request.POST.get('variant_id'))
    if variant_id is not None and cart.quantity_of(variant_id):
        delta = {'inc': 1, 'dec': -1}.get(request.POST.get('action'), 0)
        cart.set(variant_id, cart.quantity_of(variant_id) + delta)
    return redirect('orders:cart')


@require_POST
def cart_remove(request):
    variant_id = _int(request.POST.get('variant_id'))
    if variant_id is not None:
        Cart(request.session).remove(variant_id)
    return redirect('orders:cart')


def cart_detail(request):
    lines = services.get_cart_lines(Cart(request.session).items())
    return render(request, 'customer/cart.html', {
        'lines': lines,
        'total': services.calculate_order_total(lines),
        'has_problem': any(l.problem for l in lines),
    })


def _checkout_context(lines, coin_values=None, error=None, received=None):
    return {
        'lines': lines,
        'total': services.calculate_order_total(lines),
        'coin_rows': [{'cents': c, 'label': f'€{c / 100:.2f}' if c < 100 else f'€{c // 100}',
                       'value': (coin_values or {}).get(c, '')}
                      for c in services.COIN_DENOMINATIONS_CENTS],
        'error': error,
        'received': received,
    }


def checkout(request):
    cart = Cart(request.session)
    lines = services.get_cart_lines(cart.items())
    if not lines:
        messages.info(request, 'Your cart is empty.')
        return redirect('orders:cart')
    if any(l.problem for l in lines):
        messages.error(request, 'Some items in your cart are no longer available. Please review it.')
        return redirect('orders:cart')

    if request.method != 'POST':
        required = inventory_services.required_ingredients((l.variant, l.quantity) for l in lines)
        stock = inventory_services.get_stock_map()
        error = None
        if any(n > stock.get(i, 0) for i, n in required.items()):
            error = 'Sorry, we cannot make everything in your cart right now. Please adjust your cart.'
        ctx = _checkout_context(lines, error=error)
        ctx['blocked'] = bool(error)
        return render(request, 'customer/checkout.html', ctx)

    raw_coins = {c: request.POST.get(f'coin_{c}', '') for c in services.COIN_DENOMINATIONS_CENTS}
    method = Payment.Method.CARD if request.POST.get('payment_method') == 'card' else Payment.Method.CASH
    try:
        if method == Payment.Method.CARD:
            order = services.place_order(cart.items(), method=method)
        else:
            order = services.place_order(cart.items(), services.parse_coins(request.POST))
    except services.InsufficientPayment as exc:
        return render(request, 'customer/checkout.html',
                      _checkout_context(lines, raw_coins, str(exc), exc.received), status=200)
    except services.InsufficientIngredients as exc:
        return render(request, 'customer/checkout.html',
                      _checkout_context(lines, raw_coins, str(exc)) | {'blocked': True})
    except services.InvalidPayment as exc:
        return render(request, 'customer/checkout.html', _checkout_context(lines, raw_coins, str(exc)))
    except services.OrderError as exc:
        messages.error(request, str(exc))
        return redirect('orders:cart')

    cart.clear()
    placed = request.session.get(PLACED_ORDERS_KEY, [])
    request.session[PLACED_ORDERS_KEY] = placed + [order.number]
    return redirect('orders:confirmation', number=order.number)


def confirmation(request, number):
    order = get_object_or_404(Order.objects.prefetch_related('items').select_related('payment'), number=number)
    allowed = number in request.session.get(PLACED_ORDERS_KEY, []) or request.user.is_staff
    if not allowed:
        raise Http404
    return render(request, 'customer/confirmation.html', {'order': order, 'payment': order.payment})
