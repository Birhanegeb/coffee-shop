"""Order business rules, migrated from the original coffee-machine program.

original function            -> here
is_resource_sufficient       -> inventory.services.find_shortages
process_coins                -> parse_coins / coins_total
is_transaction_successful    -> calculate_change + the payment check in place_order
make_coffee                  -> inventory.services.deduct_inventory
"""
from dataclasses import dataclass
from decimal import Decimal

from django.db import transaction

from inventory import services as inventory_services
from products.models import ProductVariant

from .models import Order, OrderItem, Payment

# Euro coin values in cents (integers avoid floating-point money errors).
COIN_DENOMINATIONS_CENTS = (200, 100, 50, 20, 10, 5, 2, 1)
MAX_COINS_PER_DENOMINATION = 999


class OrderError(Exception):
    """Base class: message is safe to show to the customer."""


class EmptyCart(OrderError):
    pass


class ProductUnavailable(OrderError):
    pass


class InvalidPayment(OrderError):
    pass


class InsufficientIngredients(OrderError):
    def __init__(self, shortages):
        self.shortages = shortages
        super().__init__("Sorry, there is not enough " + " or ".join(shortages) + ".")


class InsufficientPayment(OrderError):
    def __init__(self, received, due):
        self.received, self.due = received, due
        super().__init__("Sorry, that's not enough money. Money refunded.")


@dataclass
class Line:
    variant: ProductVariant
    quantity: int
    problem: str = ''

    @property
    def unit_price(self):
        return self.variant.price

    @property
    def line_total(self):
        return self.variant.price * self.quantity


def _is_orderable(variant):
    p = variant.product
    return variant.is_enabled and p.is_active and p.is_available


def get_cart_lines(cart_items):
    """Resolve cart [(variant_id, qty)] to Lines using the CURRENT database price."""
    ids = [vid for vid, _ in cart_items]
    variants = {v.pk: v for v in ProductVariant.objects.select_related('product')
                .prefetch_related('recipe').filter(pk__in=ids)}
    lines = []
    for vid, qty in cart_items:
        variant = variants.get(vid)
        if variant is None:
            continue
        problem = '' if _is_orderable(variant) else 'No longer available.'
        lines.append(Line(variant=variant, quantity=qty, problem=problem))
    lines.sort(key=lambda l: (l.variant.product.name, l.variant.size))
    return lines


def calculate_order_total(lines):
    return sum((l.line_total for l in lines if not l.problem), Decimal('0.00'))


def parse_coins(post):
    """Read coin counts from POST data -> {cents: count}. Blank counts as 0."""
    coins = {}
    for cents in COIN_DENOMINATIONS_CENTS:
        raw = (post.get(f'coin_{cents}') or '').strip()
        if raw == '':
            coins[cents] = 0
            continue
        try:
            count = int(raw)
        except ValueError:
            raise InvalidPayment("Please enter whole numbers of coins.")
        if count < 0 or count > MAX_COINS_PER_DENOMINATION:
            raise InvalidPayment("Please enter a valid number of coins.")
        coins[cents] = count
    return coins


def coins_total(coins):
    cents = sum(int(c) * int(n) for c, n in coins.items())
    return (Decimal(cents) / 100).quantize(Decimal('0.01'))


def calculate_change(received, due):
    return (received - due).quantize(Decimal('0.01'))


@transaction.atomic
def place_order(cart_items, coins=None, method=Payment.Method.CASH):
    """Validate and complete an order atomically.

    method=CASH validates the inserted coins (original program logic). method=CARD is a
    simulation: the exact order total is accepted, nothing is collected or sent anywhere.
    Prices, availability and stock are all re-read here from the database. Inventory rows
    are locked (SELECT ... FOR UPDATE) before stock is checked, and ingredients are only
    deducted after the payment has been accepted. Any exception rolls everything back.
    """
    if not cart_items:
        raise EmptyCart("Your cart is empty.")

    lines = get_cart_lines(cart_items)
    if not lines or any(l.problem for l in lines):
        raise ProductUnavailable("Some items in your cart are no longer available.")

    total = calculate_order_total(lines)
    required = inventory_services.required_ingredients((l.variant, l.quantity) for l in lines)
    inventories = inventory_services.lock_inventories(required.keys())

    shortages = inventory_services.find_shortages(required, inventories)
    if shortages:
        raise InsufficientIngredients(shortages)

    if method == Payment.Method.CARD:
        coins, received = {}, total
    else:
        method = Payment.Method.CASH
        received = coins_total(coins or {})
        if received < total:
            raise InsufficientPayment(received, total)
    change = calculate_change(received, total)

    order = Order.objects.create(status=Order.Status.COMPLETED, total=total)
    OrderItem.objects.bulk_create([
        OrderItem(order=order, variant=l.variant, product_name=l.variant.product.name,
                  size=l.variant.size, unit_price=l.unit_price, quantity=l.quantity,
                  line_total=l.line_total)
        for l in lines
    ])
    Payment.objects.create(
        order=order, method=method, status=Payment.Status.PAID, amount_due=total, amount_received=received,
        change_returned=change, coins={str(c): n for c, n in coins.items() if n})
    inventory_services.deduct_inventory(required, inventories, order)
    return order
