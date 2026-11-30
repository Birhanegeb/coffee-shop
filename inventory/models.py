from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import F, Q


class Ingredient(models.Model):
    """A consumable resource (water, milk, coffee). Unit is fixed per ingredient."""

    name = models.CharField(max_length=50, unique=True)
    unit = models.CharField(max_length=10, help_text="e.g. ml, g")

    class Meta:
        ordering = ['name']

    def __str__(self):
        return f"{self.name} ({self.unit})"


class Inventory(models.Model):
    """Current stock level of one ingredient. Row-locked when orders are processed."""

    ingredient = models.OneToOneField(Ingredient, on_delete=models.PROTECT, related_name='inventory')
    quantity = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0'))
    min_threshold = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0'))
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name_plural = 'inventory'
        constraints = [
            models.CheckConstraint(condition=Q(quantity__gte=0), name='inventory_quantity_non_negative'),
            models.CheckConstraint(condition=Q(min_threshold__gte=0), name='inventory_threshold_non_negative'),
        ]

    @property
    def is_low(self):
        return self.quantity <= self.min_threshold

    def __str__(self):
        return f"{self.ingredient.name}: {self.quantity}{self.ingredient.unit}"


class InventoryTransaction(models.Model):
    class Reason(models.TextChoices):
        INITIAL = 'initial', 'Initial stock'
        REFILL = 'refill', 'Refill'
        ADJUSTMENT = 'adjustment', 'Manual adjustment'
        ORDER = 'order', 'Order consumption'

    inventory = models.ForeignKey(Inventory, on_delete=models.PROTECT, related_name='transactions')
    change = models.DecimalField(max_digits=12, decimal_places=2, help_text="Signed: negative = consumed")
    balance_after = models.DecimalField(max_digits=12, decimal_places=2)
    reason = models.CharField(max_length=20, choices=Reason.choices)
    order = models.ForeignKey('orders.Order', null=True, blank=True, on_delete=models.PROTECT,
                              related_name='inventory_transactions')
    performed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                     on_delete=models.SET_NULL)
    note = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at', '-id']
        indexes = [models.Index(fields=['inventory', '-created_at'])]
        constraints = [
            models.CheckConstraint(condition=Q(balance_after__gte=0), name='invtx_balance_non_negative'),
        ]

    def __str__(self):
        return f"{self.inventory.ingredient.name} {self.change:+} ({self.reason})"
