"""Read-side queries for the customer catalogue."""
from django.db.models import Prefetch, Sum

from inventory.services import get_stock_map, variant_is_orderable
from orders.models import Order, OrderItem

from .models import Category, Product, ProductVariant

SIZE_ORDER = {'S': 0, 'M': 1, 'L': 2}


def load_catalogue(category_slug=None):
    """Active products with their ENABLED variants, annotated for display."""
    qs = (Product.objects.filter(is_active=True).select_related('category')
          .prefetch_related(Prefetch(
              'variants',
              queryset=ProductVariant.objects.filter(is_enabled=True).prefetch_related('recipe'))))
    if category_slug:
        qs = qs.filter(category__slug=category_slug)
    stock = get_stock_map()
    products = []
    for p in qs:
        variants = sorted(p.variants.all(), key=lambda v: SIZE_ORDER.get(v.size, 9))
        if not variants:
            continue  # nothing priced/enabled: not shown to customers
        for v in variants:
            v.orderable = p.is_available and variant_is_orderable(v, stock)
        p.shop_variants = variants
        p.shop_available = any(v.orderable for v in variants)
        p.has_size_choice = len(variants) > 1
        p.single_variant = variants[0] if len(variants) == 1 else None
        p.min_price = min(v.price for v in variants)
        products.append(p)
    return products


def popular_products(products, limit=3):
    """Best sellers among `products`, by units in completed orders. Empty if no sales yet."""
    rows = (OrderItem.objects.filter(order__status=Order.Status.COMPLETED, variant__isnull=False)
            .values('variant__product_id').annotate(n=Sum('quantity')).order_by('-n')[:limit * 3])
    by_id = {p.pk: p for p in products}
    return [by_id[r['variant__product_id']] for r in rows if r['variant__product_id'] in by_id][:limit]


def active_categories():
    return Category.objects.filter(products__is_active=True).distinct()
