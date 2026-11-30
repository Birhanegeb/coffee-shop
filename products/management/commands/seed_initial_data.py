"""Seed the original coffee-machine menu and a shop-realistic starting inventory.

Idempotent: safe to run repeatedly; never overwrites prices or stock that already exist.

Medium = the original MENU recipes and prices. Small = 75%, Large = 125% of the Medium
recipe. Small/Large prices are NOT specified by the brief, so they are created with the
Medium price as a placeholder and left DISABLED until an administrator sets real prices.
"""
from decimal import Decimal

from django.core.management.base import BaseCommand
from django.db import transaction

from inventory.models import Ingredient, Inventory, InventoryTransaction
from products.models import Category, Product, ProductRecipe, ProductVariant

INGREDIENTS = {  # name: (unit, starting stock, low-stock threshold = 20%)
    'Water': ('ml', Decimal('20000'), Decimal('4000')),
    'Milk': ('ml', Decimal('10000'), Decimal('2000')),
    'Coffee': ('g', Decimal('2000'), Decimal('400')),
}

# From the original MENU dictionary (Medium size).
MENU = {
    'Espresso': {'price': Decimal('1.50'), 'recipe': {'Water': 50, 'Coffee': 18},
                 'description': 'A concentrated shot of freshly ground coffee.'},
    'Latte': {'price': Decimal('2.50'), 'recipe': {'Water': 200, 'Milk': 150, 'Coffee': 24},
              'description': 'Espresso with plenty of steamed milk.'},
    'Cappuccino': {'price': Decimal('3.00'), 'recipe': {'Water': 250, 'Milk': 100, 'Coffee': 24},
                   'description': 'Espresso with steamed milk and a thick layer of foam.'},
}

SIZE_FACTORS = {'S': Decimal('0.75'), 'M': Decimal('1.00'), 'L': Decimal('1.25')}


class Command(BaseCommand):
    help = 'Seed original menu, recipes and initial inventory.'

    @transaction.atomic
    def handle(self, *args, **opts):
        ingredients = {}
        for name, (unit, stock, threshold) in INGREDIENTS.items():
            ing, _ = Ingredient.objects.get_or_create(name=name, defaults={'unit': unit})
            inv, created = Inventory.objects.get_or_create(
                ingredient=ing, defaults={'quantity': stock, 'min_threshold': threshold})
            if created:
                InventoryTransaction.objects.create(
                    inventory=inv, change=stock, balance_after=stock,
                    reason=InventoryTransaction.Reason.INITIAL, note='Seed data')
            ingredients[name] = ing

        category, _ = Category.objects.get_or_create(name='Coffee')
        for order, (name, spec) in enumerate(MENU.items()):
            product, _ = Product.objects.get_or_create(
                name=name, defaults={'description': spec['description'], 'category': category,
                                     'is_featured': True, 'sort_order': order})
            for size, factor in SIZE_FACTORS.items():
                variant, created = ProductVariant.objects.get_or_create(
                    product=product, size=size,
                    defaults={'price': spec['price'], 'is_enabled': size == 'M'})
                if created:
                    for ing_name, qty in spec['recipe'].items():
                        ProductRecipe.objects.create(
                            variant=variant, ingredient=ingredients[ing_name],
                            quantity=(Decimal(qty) * factor).quantize(Decimal('0.01')))
        self.stdout.write(self.style.SUCCESS('Seed complete.'))
