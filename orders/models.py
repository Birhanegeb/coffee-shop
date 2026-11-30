from decimal import Decimal

from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q


class Order(models.Model):
    class Status(models.TextChoices):
        PENDING = 'pending', 'Pending'
        COMPLETED = 'completed', 'Completed'
        FAILED = 'failed', 'Failed'
        CANCELLED = 'cancelled', 'Cancelled'

    # Human-friendly number; set from the PK after insert.
    number = models.CharField(max_length=20, unique=True, blank=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    total = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal('0'))
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [models.Index(fields=['status', '-created_at']), models.Index(fields=['-created_at'])]
        constraints = [models.CheckConstraint(condition=Q(total__gte=0), name='order_total_non_negative')]

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        if not self.number:
            self.number = f"CS-{self.pk:06d}"
            super().save(update_fields=['number'])

    def __str__(self):
        return self.number or f"Order #{self.pk}"


class OrderItem(models.Model):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name='items')
    variant = models.ForeignKey('products.ProductVariant', null=True, on_delete=models.SET_NULL,
                                related_name='order_items')
    # Snapshots: historical orders keep the purchase-time name, size and price.
    product_name = models.CharField(max_length=100)
    size = models.CharField(max_length=1)
    unit_price = models.DecimalField(max_digits=8, decimal_places=2)
    quantity = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    line_total = models.DecimalField(max_digits=10, decimal_places=2)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(quantity__gte=1), name='orderitem_quantity_positive'),
            models.CheckConstraint(condition=Q(unit_price__gt=0), name='orderitem_price_positive'),
        ]

    @property
    def size_label(self):
        from products.models import ProductVariant
        return ProductVariant.Size(self.size).label

    def __str__(self):
        return f"{self.quantity} x {self.product_name} ({self.size})"


class Payment(models.Model):
    # Insufficient payments are rejected before any Order exists (as in the original
    # program: no money kept, nothing made), so only successful payments are stored.
    class Status(models.TextChoices):
        PAID = 'paid', 'Paid'

    class Method(models.TextChoices):
        CASH = 'cash', 'Cash'
        CARD = 'card', 'Card'

    order = models.OneToOneField(Order, on_delete=models.CASCADE, related_name='payment')
    method = models.CharField(max_length=10, choices=Method.choices, default=Method.CASH)
    status = models.CharField(max_length=20, choices=Status.choices)
    amount_due = models.DecimalField(max_digits=10, decimal_places=2)
    amount_received = models.DecimalField(max_digits=10, decimal_places=2)
    change_returned = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal('0'))
    # Coin counts inserted, e.g. {"200": 1, "50": 2} keyed by value in cents.
    coins = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(amount_received__gte=0), name='payment_received_non_negative'),
            models.CheckConstraint(condition=Q(change_returned__gte=0), name='payment_change_non_negative'),
        ]

    def __str__(self):
        return f"Payment for {self.order} ({self.status})"
