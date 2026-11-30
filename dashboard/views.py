from django.contrib import messages
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from accounts.permissions import dashboard_permission
from inventory import services as stock
from inventory.models import Inventory, InventoryTransaction
from orders import reports
from orders.models import Order, OrderItem
from products.models import Product

from .forms import OrderFilterForm, ProductEditForm

PAGE_SIZE = 25


def _page(request, qs, size=PAGE_SIZE):
    return Paginator(qs, size).get_page(request.GET.get('page'))


def _querystring(request):
    q = request.GET.copy()
    q.pop('page', None)
    return q.urlencode()


# ---------------------------------------------------------------- overview
@dashboard_permission('orders.view_order')
def index(request):
    return render(request, 'dashboard/index.html', {
        'nav': 'overview',
        'summary': reports.revenue_summary(),
        'product_count': Product.objects.filter(is_active=True).count(),
        'inventories': Inventory.objects.select_related('ingredient').order_by('ingredient__name'),
        'recent_orders': Order.objects.select_related('payment').prefetch_related('items')[:8],
        'daily': reports.revenue_series('day', 14),
    })


# ---------------------------------------------------------------- products
@dashboard_permission('products.view_product')
def products(request):
    items = Product.objects.select_related('category').prefetch_related('variants').order_by('sort_order', 'name')
    return render(request, 'dashboard/products.html', {'products': items, 'nav': 'products'})


def _product_form(request, product):
    form = ProductEditForm(request.POST or None, request.FILES or None, instance=product)
    if request.method == 'POST' and form.is_valid():
        saved = form.save()
        messages.success(request, f'"{saved.name}" saved. Price and availability changes apply to new orders immediately.')
        return redirect('dashboard:products')
    return render(request, 'dashboard/product_form.html', {'form': form, 'product': product, 'nav': 'products'})


@dashboard_permission('products.add_product')
def product_create(request):
    return _product_form(request, None)


@dashboard_permission('products.change_product')
def product_edit(request, pk):
    return _product_form(request, get_object_or_404(Product, pk=pk))


@require_POST
@dashboard_permission('products.change_product')
def product_toggle(request, pk):
    product = get_object_or_404(Product, pk=pk)
    field = request.POST.get('field')
    if field not in ('is_active', 'is_available'):
        messages.error(request, 'Invalid action.')
    else:
        setattr(product, field, not getattr(product, field))
        product.save(update_fields=[field, 'updated_at'])
        label = 'active' if field == 'is_active' else 'available'
        state = label if getattr(product, field) else f'not {label}'
        messages.success(request, f'"{product.name}" is now {state}.')
    return redirect('dashboard:products')


@require_POST
@dashboard_permission('products.delete_product')
def product_delete(request, pk):
    product = get_object_or_404(Product, pk=pk)
    if OrderItem.objects.filter(variant__product=product).exists():
        messages.error(request, f'"{product.name}" has order history and cannot be deleted. Deactivate it instead.')
    else:
        name = product.name
        product.delete()
        messages.success(request, f'"{name}" deleted.')
    return redirect('dashboard:products')


# ---------------------------------------------------------------- inventory
@dashboard_permission('inventory.view_inventory')
def inventory(request):
    items = Inventory.objects.select_related('ingredient').order_by('ingredient__name')
    return render(request, 'dashboard/inventory.html', {'inventories': items, 'nav': 'inventory'})


def _stock_action(request, pk, perform):
    try:
        inv = perform()
        messages.success(request, f'{inv.ingredient.name} updated: {inv.quantity.normalize():f} {inv.ingredient.unit} in stock.')
    except stock.InventoryError as exc:
        messages.error(request, str(exc))
    return redirect('dashboard:inventory')


@require_POST
@dashboard_permission('inventory.change_inventory')
def inventory_refill(request, pk):
    get_object_or_404(Inventory, pk=pk)

    def perform():
        amount = stock.parse_quantity(request.POST.get('amount'))
        return stock.refill_stock(pk, amount, request.user, request.POST.get('note', ''))
    return _stock_action(request, pk, perform)


@require_POST
@dashboard_permission('inventory.change_inventory')
def inventory_adjust(request, pk):
    get_object_or_404(Inventory, pk=pk)

    def perform():
        qty = stock.parse_quantity(request.POST.get('quantity'), allow_zero=True)
        return stock.adjust_stock(pk, qty, request.user, request.POST.get('note', ''))
    return _stock_action(request, pk, perform)


@require_POST
@dashboard_permission('inventory.change_inventory')
def inventory_threshold(request, pk):
    get_object_or_404(Inventory, pk=pk)

    def perform():
        return stock.set_threshold(pk, stock.parse_quantity(request.POST.get('threshold'), allow_zero=True))
    return _stock_action(request, pk, perform)


@dashboard_permission('inventory.view_inventorytransaction')
def inventory_history(request):
    qs = InventoryTransaction.objects.select_related('inventory__ingredient', 'order', 'performed_by')
    ingredient = request.GET.get('ingredient')
    reason = request.GET.get('reason')
    if ingredient and ingredient.isdigit():
        qs = qs.filter(inventory__ingredient_id=int(ingredient))
    if reason in InventoryTransaction.Reason.values:
        qs = qs.filter(reason=reason)
    return render(request, 'dashboard/inventory_history.html', {
        'page': _page(request, qs), 'nav': 'inventory', 'qs': _querystring(request),
        'inventories': Inventory.objects.select_related('ingredient').order_by('ingredient__name'),
        'reasons': InventoryTransaction.Reason.choices,
        'sel_ingredient': ingredient or '', 'sel_reason': reason or '',
    })


# ---------------------------------------------------------------- orders
@dashboard_permission('orders.view_order')
def orders(request):
    form = OrderFilterForm(request.GET or None)
    qs = Order.objects.select_related('payment').prefetch_related('items')
    if form.is_valid():
        d = form.cleaned_data
        if d['q']:
            qs = qs.filter(number__icontains=d['q'].strip())
        if d['status']:
            qs = qs.filter(status=d['status'])
        if d['date_from']:
            qs = qs.filter(created_at__date__gte=d['date_from'])
        if d['date_to']:
            qs = qs.filter(created_at__date__lte=d['date_to'])
    return render(request, 'dashboard/orders.html', {
        'form': form, 'page': _page(request, qs), 'nav': 'orders', 'qs': _querystring(request)})


@dashboard_permission('orders.view_order')
def order_detail(request, pk):
    order = get_object_or_404(Order.objects.select_related('payment').prefetch_related('items'), pk=pk)
    return render(request, 'dashboard/order_detail.html', {
        'order': order, 'nav': 'orders',
        'movements': order.inventory_transactions.select_related('inventory__ingredient')})


# ---------------------------------------------------------------- reports
@dashboard_permission('orders.view_order')
def sales_reports(request):
    period = request.GET.get('period')
    if period not in reports.PERIODS:
        period = 'month'
    sales = reports.product_sales(reports.period_start(period))
    return render(request, 'dashboard/reports.html', {
        'nav': 'reports', 'period': period, 'periods': reports.PERIODS,
        'summary': reports.revenue_summary(),
        'daily': reports.revenue_series('day', 14),
        'weekly': reports.revenue_series('week', 8),
        'monthly': reports.revenue_series('month', 6),
        'sales': sales, 'popular': sales[:5],
        'transactions': Order.objects.select_related('payment').order_by('-created_at')[:15],
    })
