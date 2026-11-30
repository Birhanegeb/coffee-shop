"""Revenue and sales reporting. Only COMPLETED orders count as revenue."""
from datetime import datetime, time, timedelta
from decimal import Decimal

from django.db.models import Count, Sum
from django.db.models.functions import TruncDate, TruncMonth, TruncWeek
from django.utils import timezone

from .models import Order, OrderItem

ZERO = Decimal('0.00')
PERIODS = ('today', 'week', 'month', 'all')


def _day_start(d):
    return timezone.make_aware(datetime.combine(d, time.min))


def completed():
    return Order.objects.filter(status=Order.Status.COMPLETED)


def period_start(period, today=None):
    """Start of today / this ISO week (Monday) / this month, in the shop's time zone."""
    today = today or timezone.localdate()
    if period == 'today':
        return _day_start(today)
    if period == 'week':
        return _day_start(today - timedelta(days=today.weekday()))
    if period == 'month':
        return _day_start(today.replace(day=1))
    return None  # 'all'


def revenue_between(start=None, end=None):
    qs = completed()
    if start:
        qs = qs.filter(created_at__gte=start)
    if end:
        qs = qs.filter(created_at__lt=end)
    agg = qs.aggregate(total=Sum('total'), orders=Count('id'))
    return {'revenue': agg['total'] or ZERO, 'orders': agg['orders']}


def revenue_summary(today=None):
    return {p: revenue_between(period_start(p, today)) for p in PERIODS}


def _month_back(first_of_month, n):
    y, m = first_of_month.year, first_of_month.month - n
    while m < 1:
        m += 12
        y -= 1
    return first_of_month.replace(year=y, month=m)


def revenue_series(granularity, count, today=None):
    """Zero-filled revenue per day / week (Mon-Sun) / month, oldest first, with bar heights."""
    today = today or timezone.localdate()
    tz = timezone.get_current_timezone()
    if granularity == 'day':
        keys = [today - timedelta(days=i) for i in range(count - 1, -1, -1)]
        trunc, fmt = TruncDate('created_at', tzinfo=tz), '%d %b'
    elif granularity == 'week':
        monday = today - timedelta(days=today.weekday())
        keys = [monday - timedelta(weeks=i) for i in range(count - 1, -1, -1)]
        trunc, fmt = TruncWeek('created_at', tzinfo=tz), '%d %b'
    else:
        first = today.replace(day=1)
        keys = [_month_back(first, i) for i in range(count - 1, -1, -1)]
        trunc, fmt = TruncMonth('created_at', tzinfo=tz), '%b %Y'

    rows = (completed().filter(created_at__gte=_day_start(keys[0]))
            .annotate(bucket=trunc).values('bucket').annotate(total=Sum('total')))
    totals = {}
    for r in rows:
        b = r['bucket']
        totals[b.date() if isinstance(b, datetime) else b] = r['total']

    series = [{'label': k.strftime(fmt), 'total': totals.get(k, ZERO)} for k in keys]
    top = max((s['total'] for s in series), default=ZERO)
    for s in series:
        s['pct'] = 0 if not top else max(3, int(s['total'] / top * 100)) if s['total'] else 0
    return series


def product_sales(start=None):
    """Units and revenue per drink (by purchase-time name), best sellers first."""
    qs = OrderItem.objects.filter(order__status=Order.Status.COMPLETED)
    if start:
        qs = qs.filter(order__created_at__gte=start)
    rows = list(qs.values('product_name').annotate(units=Sum('quantity'), revenue=Sum('line_total'))
                .order_by('-units', 'product_name'))
    total = sum((r['revenue'] for r in rows), ZERO)
    for r in rows:
        r['share'] = int(r['revenue'] / total * 100) if total else 0
    return rows
