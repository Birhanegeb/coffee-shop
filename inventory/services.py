"""Inventory business rules (originally is_resource_sufficient / make_coffee)."""
from collections import defaultdict
from decimal import Decimal

from .models import Inventory, InventoryTransaction


def required_ingredients(lines):
    """Total ingredient need for [(variant, quantity), ...] -> {ingredient_id: Decimal}."""
    required = defaultdict(Decimal)
    for variant, quantity in lines:
        for recipe_line in variant.recipe.all():
            required[recipe_line.ingredient_id] += recipe_line.quantity * quantity
    return dict(required)


def get_stock_map():
    """Unlocked read of current stock, for display only: {ingredient_id: quantity}."""
    return dict(Inventory.objects.values_list('ingredient_id', 'quantity'))


def variant_is_orderable(variant, stock_map, quantity=1):
    """True when stock covers `quantity` units of this variant (display-level check)."""
    for recipe_line in variant.recipe.all():
        if recipe_line.quantity * quantity > stock_map.get(recipe_line.ingredient_id, Decimal('0')):
            return False
    return True


def lock_inventories(ingredient_ids):
    """Lock inventory rows for the transaction. Fixed ordering avoids deadlocks."""
    rows = (Inventory.objects.select_for_update(of=('self',))
            .select_related('ingredient')
            .filter(ingredient_id__in=list(ingredient_ids))
            .order_by('ingredient_id'))
    return {row.ingredient_id: row for row in rows}


def find_shortages(required, inventories):
    """Names of ingredients that cannot cover the requirement (empty list = sufficient)."""
    from .models import Ingredient
    shortages = []
    for ingredient_id, needed in required.items():
        row = inventories.get(ingredient_id)
        if row is None or needed > row.quantity:
            name = row.ingredient.name if row else Ingredient.objects.get(pk=ingredient_id).name
            shortages.append(name.lower())
    return shortages


def deduct_inventory(required, inventories, order):
    """Deduct stock and write the history. Call only inside the order transaction,
    after the rows were locked and payment was accepted."""
    for ingredient_id, needed in required.items():
        row = inventories[ingredient_id]
        row.quantity -= needed
        row.save(update_fields=['quantity', 'updated_at'])
        InventoryTransaction.objects.create(
            inventory=row, change=-needed, balance_after=row.quantity,
            reason=InventoryTransaction.Reason.ORDER, order=order)


# ---------------------------------------------------------------- admin stock management
from decimal import InvalidOperation  # noqa: E402

from django.db import transaction  # noqa: E402

MAX_QUANTITY = Decimal('9999999999.99')


class InventoryError(Exception):
    """Message is safe to show to the administrator."""


def parse_quantity(raw, *, allow_zero=False):
    try:
        value = Decimal((raw or '').strip())
        if not value.is_finite():
            raise InvalidOperation
        value = value.quantize(Decimal('0.01'))
    except InvalidOperation:
        raise InventoryError('Enter a valid number (up to 2 decimals).')
    if value < 0 or (value == 0 and not allow_zero):
        raise InventoryError('Enter a number greater than zero.' if not allow_zero else 'Value cannot be negative.')
    if value > MAX_QUANTITY:
        raise InventoryError('That number is too large.')
    return value


def _lock(inventory_id):
    return (Inventory.objects.select_for_update(of=('self',)).select_related('ingredient')
            .get(pk=inventory_id))


@transaction.atomic
def refill_stock(inventory_id, amount, user=None, note=''):
    inv = _lock(inventory_id)
    new_quantity = inv.quantity + amount
    if new_quantity > MAX_QUANTITY:
        raise InventoryError('That would exceed the maximum stock value.')
    inv.quantity = new_quantity
    inv.save(update_fields=['quantity', 'updated_at'])
    InventoryTransaction.objects.create(
        inventory=inv, change=amount, balance_after=new_quantity,
        reason=InventoryTransaction.Reason.REFILL, performed_by=user, note=note.strip()[:255])
    return inv


@transaction.atomic
def adjust_stock(inventory_id, new_quantity, user, note):
    """Set stock to an exact counted value. A note is mandatory (audit trail)."""
    if not (note or '').strip():
        raise InventoryError('Please add a note explaining the adjustment.')
    inv = _lock(inventory_id)
    change = new_quantity - inv.quantity
    if change == 0:
        raise InventoryError('The quantity is unchanged.')
    inv.quantity = new_quantity
    inv.save(update_fields=['quantity', 'updated_at'])
    InventoryTransaction.objects.create(
        inventory=inv, change=change, balance_after=new_quantity,
        reason=InventoryTransaction.Reason.ADJUSTMENT, performed_by=user, note=note.strip()[:255])
    return inv


@transaction.atomic
def set_threshold(inventory_id, threshold):
    inv = _lock(inventory_id)
    inv.min_threshold = threshold
    inv.save(update_fields=['min_threshold', 'updated_at'])
    return inv
