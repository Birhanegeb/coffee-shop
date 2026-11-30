from decimal import Decimal

from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q
from django.utils.text import slugify


class Category(models.Model):
    name = models.CharField(max_length=60, unique=True)
    slug = models.SlugField(max_length=70, unique=True, blank=True)
    sort_order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ['sort_order', 'name']
        verbose_name_plural = 'categories'

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.name)
        super().save(*args, **kwargs)

    def __str__(self):
        return self.name


class Product(models.Model):
    category = models.ForeignKey(Category, null=True, blank=True, on_delete=models.SET_NULL,
                                 related_name='products')
    name = models.CharField(max_length=100, unique=True)
    slug = models.SlugField(max_length=110, unique=True, blank=True)
    description = models.TextField(blank=True)
    image = models.ImageField(upload_to='products/', blank=True)
    is_active = models.BooleanField(default=True, help_text="Inactive products are hidden (soft delete).")
    is_available = models.BooleanField(default=True, help_text="Temporarily disable ordering.")
    is_featured = models.BooleanField(default=False)
    sort_order = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['sort_order', 'name']

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.name)
        super().save(*args, **kwargs)

    def __str__(self):
        return self.name


class ProductVariant(models.Model):
    """One orderable size of a product, with its own price (EUR) and recipe."""

    class Size(models.TextChoices):
        SMALL = 'S', 'Small'
        MEDIUM = 'M', 'Medium'
        LARGE = 'L', 'Large'

    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name='variants')
    size = models.CharField(max_length=1, choices=Size.choices)
    price = models.DecimalField(max_digits=8, decimal_places=2, validators=[MinValueValidator(Decimal('0.01'))])
    is_enabled = models.BooleanField(default=True, help_text="Admin toggle for offering this size.")

    class Meta:
        ordering = ['product', 'size']
        constraints = [
            models.UniqueConstraint(fields=['product', 'size'], name='unique_product_size'),
            models.CheckConstraint(condition=Q(price__gt=0), name='variant_price_positive'),
        ]
        indexes = [models.Index(fields=['product', 'is_enabled'])]

    @property
    def label(self):
        return f"{self.product.name} ({self.get_size_display()})"

    def __str__(self):
        return self.label


class ProductRecipe(models.Model):
    """Ingredient requirement for one variant (replaces the MENU['ingredients'] dict)."""

    variant = models.ForeignKey(ProductVariant, on_delete=models.CASCADE, related_name='recipe')
    ingredient = models.ForeignKey('inventory.Ingredient', on_delete=models.PROTECT, related_name='recipe_lines')
    quantity = models.DecimalField(max_digits=10, decimal_places=2, validators=[MinValueValidator(Decimal('0.01'))])

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['variant', 'ingredient'], name='unique_variant_ingredient'),
            models.CheckConstraint(condition=Q(quantity__gt=0), name='recipe_quantity_positive'),
        ]

    def __str__(self):
        return f"{self.variant}: {self.quantity}{self.ingredient.unit} {self.ingredient.name}"
