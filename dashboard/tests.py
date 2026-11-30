import io
import tempfile
import time
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from accounts.middleware import LAST_ACTIVITY_KEY
from inventory.models import Ingredient, Inventory, InventoryTransaction
from orders import reports
from orders.models import Order, OrderItem
from products.models import Product, ProductVariant

User = get_user_model()
PW = 'a-long-test-pass-1'


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])  # fast, tests only
class DashboardTestCase(TestCase):
    def setUp(self):
        call_command('seed_initial_data', stdout=io.StringIO())
        self.group = Group.objects.get(name='Administrators')
        self.admin = User.objects.create_user('boss', password=PW, is_staff=True)
        self.admin.groups.add(self.group)
        self.owner = User.objects.create_superuser('owner', 'o@example.com', PW)
        self.limited = User.objects.create_user('limited', password=PW, is_staff=True)  # no group
        self.customer = User.objects.create_user('cust', password=PW)                   # not staff
        self.latte_m = ProductVariant.objects.get(product__name='Latte', size='M')

    def login(self, user):
        self.client.logout()
        self.assertTrue(self.client.login(username=user.username, password=PW))

    def stock(self, name):
        return Inventory.objects.get(ingredient__name=name).quantity

    def buy(self, variant=None, qty=1, method='card', client=None):
        """Complete a customer order through the real shop views."""
        c = client or Client()
        variant = variant or self.latte_m
        c.post(reverse('orders:cart_add'), {'variant_id': variant.pk, 'quantity': qty})
        data = {'payment_method': method}
        if method == 'cash':
            data['coin_200'] = 20
        c.post(reverse('orders:checkout'), data)
        return Order.objects.order_by('-id').first()

    @staticmethod
    def payload(product, **overrides):
        """Full form data exactly as the browser would post the product's current state."""
        data = {'name': product.name, 'description': product.description, 'sort_order': product.sort_order,
                'category': product.category_id or ''}
        for flag in ('is_active', 'is_available', 'is_featured'):
            if getattr(product, flag):
                data[flag] = 'on'
        for v in product.variants.prefetch_related('recipe'):
            if v.is_enabled:
                data[f'enabled_{v.size}'] = 'on'
            data[f'price_{v.size}'] = str(v.price)
            for r in v.recipe.all():
                data[f'recipe_{v.size}_{r.ingredient_id}'] = str(r.quantity)
        data.update(overrides)
        return {k: v for k, v in data.items() if v is not None}


class PermissionTests(DashboardTestCase):
    def urls(self):
        return [reverse('dashboard:index'), reverse('dashboard:products'), reverse('dashboard:product_create'),
                reverse('dashboard:product_edit', args=[self.latte_m.product_id]),
                reverse('dashboard:inventory'), reverse('dashboard:inventory_history'),
                reverse('dashboard:orders'), reverse('dashboard:reports'), reverse('accounts:users'),
                reverse('accounts:user_create')]

    def test_anonymous_redirected_to_login(self):
        for url in self.urls():
            r = self.client.get(url)
            self.assertEqual(r.status_code, 302, url)
            self.assertTrue(r.headers['Location'].startswith('/accounts/login/?next='), url)

    def test_customer_account_gets_403(self):
        self.login(self.customer)
        for url in self.urls():
            self.assertEqual(self.client.get(url).status_code, 403, url)

    def test_staff_without_role_gets_403(self):
        self.login(self.limited)
        for url in self.urls():
            self.assertEqual(self.client.get(url).status_code, 403, url)

    def test_administrator_and_owner_can_open_everything(self):
        for user in (self.admin, self.owner):
            self.login(user)
            for url in self.urls():
                self.assertEqual(self.client.get(url).status_code, 200, f'{user} {url}')

    def test_mutating_endpoints_are_enforced_on_the_server(self):
        pk = self.latte_m.product_id
        inv = Inventory.objects.get(ingredient__name='Milk')
        calls = [(reverse('dashboard:product_toggle', args=[pk]), {'field': 'is_active'}),
                 (reverse('dashboard:product_delete', args=[pk]), {}),
                 (reverse('dashboard:inventory_refill', args=[inv.pk]), {'amount': '5'}),
                 (reverse('dashboard:inventory_adjust', args=[inv.pk]), {'quantity': '1', 'note': 'x'}),
                 (reverse('dashboard:inventory_threshold', args=[inv.pk]), {'threshold': '1'})]
        for who, expected in ((None, 302), (self.customer, 403), (self.limited, 403)):
            self.client.logout()
            if who:
                self.login(who)
            for url, data in calls:
                self.assertEqual(self.client.post(url, data).status_code, expected, f'{who} {url}')
        self.assertTrue(Product.objects.get(pk=pk).is_active)
        self.assertEqual(self.stock('Milk'), Decimal('10000.00'))

    def test_get_on_post_only_endpoints_not_allowed(self):
        self.login(self.admin)
        self.assertEqual(self.client.get(reverse('dashboard:product_delete', args=[self.latte_m.product_id])).status_code, 405)

    def test_group_permissions_defined_in_code(self):
        perms = set(self.group.permissions.values_list('content_type__app_label', 'codename'))
        for needed in [('products', 'change_product'), ('products', 'delete_product'), ('inventory', 'change_inventory'),
                       ('orders', 'view_order'), ('auth', 'add_user')]:
            self.assertIn(needed, perms)
        for forbidden in [('orders', 'change_order'), ('orders', 'delete_order'), ('inventory', 'delete_inventory'),
                          ('auth', 'delete_user')]:
            self.assertNotIn(forbidden, perms)

    def test_dashboard_pages_are_not_cacheable(self):
        self.login(self.admin)
        cc = self.client.get(reverse('dashboard:index')).headers['Cache-Control']
        self.assertIn('no-store', cc)

    def test_login_only_for_staff_and_redirects_to_dashboard(self):
        r = self.client.post(reverse('accounts:login'), {'username': 'cust', 'password': PW})
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'Incorrect username or password')
        r = self.client.post(reverse('accounts:login'), {'username': 'boss', 'password': 'wrong'})
        self.assertContains(r, 'Incorrect username or password')
        r = self.client.post(reverse('accounts:login'), {'username': 'boss', 'password': PW})
        self.assertRedirects(r, reverse('dashboard:index'))

    def test_logout_requires_post_and_ends_session(self):
        self.login(self.admin)
        self.assertEqual(self.client.get(reverse('accounts:logout')).status_code, 405)
        self.assertEqual(self.client.post(reverse('accounts:logout')).status_code, 302)
        self.assertEqual(self.client.get(reverse('dashboard:index')).status_code, 302)


def png(name='drink.png'):
    buf = io.BytesIO()
    Image.new('RGB', (8, 8), (120, 80, 50)).save(buf, 'PNG')
    return SimpleUploadedFile(name, buf.getvalue(), content_type='image/png')


class ProductManagementTests(DashboardTestCase):
    def ing(self, name):
        return Ingredient.objects.get(name=name).pk

    def new_payload(self, **extra):
        data = {'name': 'Flat White', 'description': 'Smooth.', 'sort_order': 5, 'is_active': 'on',
                'is_available': 'on', 'enabled_M': 'on', 'price_M': '3.20',
                f'recipe_M_{self.ing("Water")}': '60', f'recipe_M_{self.ing("Coffee")}': '20',
                f'recipe_M_{self.ing("Milk")}': '120'}
        data.update(extra)
        return data

    def test_create_product_with_sizes_and_recipes(self):
        self.login(self.admin)
        data = self.new_payload(enabled_L='on', price_L='4.10', **{f'recipe_L_{self.ing("Milk")}': '200',
                                                                    f'recipe_L_{self.ing("Water")}': '80'})
        r = self.client.post(reverse('dashboard:product_create'), data)
        self.assertRedirects(r, reverse('dashboard:products'))
        p = Product.objects.get(name='Flat White')
        self.assertEqual(p.slug, 'flat-white')
        self.assertEqual(set(p.variants.values_list('size', flat=True)), {'M', 'L'})   # Small never created
        m = p.variants.get(size='M')
        self.assertEqual((m.price, m.is_enabled), (Decimal('3.20'), True))
        self.assertEqual(m.recipe.get(ingredient__name='Milk').quantity, Decimal('120.00'))
        self.assertEqual(p.variants.get(size='L').price, Decimal('4.10'))
        self.assertContains(self.client.get(reverse('products:menu')), 'Flat White')

    def test_validation_errors(self):
        self.login(self.admin)
        url = reverse('dashboard:product_create')
        cases = {
            'no size enabled': self.new_payload(enabled_M=None),
            'enabled without price': self.new_payload(price_M=''),
            'zero price': self.new_payload(price_M='0'),
            'negative price': self.new_payload(price_M='-1'),
            'no recipe': {k: v for k, v in self.new_payload().items() if not k.startswith('recipe_')},
            'negative amount': self.new_payload(**{f'recipe_M_{self.ing("Milk")}': '-5'}),
            'duplicate name': self.new_payload(name='Latte'),
            'bad price text': self.new_payload(price_M='abc'),
        }
        for label, data in cases.items():
            r = self.client.post(url, {k: v for k, v in data.items() if v is not None})
            self.assertEqual(r.status_code, 200, label)
            self.assertFalse(Product.objects.filter(name='Flat White').exists(), label)

    def test_price_change_affects_new_orders_but_not_history(self):
        old_order = self.buy()
        self.assertEqual(old_order.total, Decimal('2.50'))
        self.login(self.admin)
        p = self.latte_m.product
        r = self.client.post(reverse('dashboard:product_edit', args=[p.pk]), self.payload(p, price_M='3.75'))
        self.assertRedirects(r, reverse('dashboard:products'))
        self.latte_m.refresh_from_db()
        self.assertEqual(self.latte_m.price, Decimal('3.75'))
        self.assertEqual(OrderItem.objects.get(order=old_order).unit_price, Decimal('2.50'))   # history intact
        new_order = self.buy()
        self.assertEqual(new_order.total, Decimal('3.75'))
        self.assertContains(Client().get(reverse('products:menu')), '€3.75')

    def test_price_change_applies_to_existing_cart_immediately(self):
        shopper = Client()
        shopper.post(reverse('orders:cart_add'), {'variant_id': self.latte_m.pk})
        self.login(self.admin)
        p = self.latte_m.product
        self.client.post(reverse('dashboard:product_edit', args=[p.pk]), self.payload(p, price_M='2.80'))
        self.assertContains(shopper.get(reverse('orders:cart')), '€2.80')

    def test_enabling_size_shows_selector_and_disabling_hides_it(self):
        self.login(self.admin)
        p = self.latte_m.product
        data = self.payload(p, enabled_S='on', price_S='2.00', enabled_L='on', price_L='3.30')
        self.client.post(reverse('dashboard:product_edit', args=[p.pk]), data)
        html = Client().get(reverse('products:menu')).content.decode()
        self.assertIn('€2.00', html)
        self.assertIn('€3.30', html)
        self.assertIn('class="sizes"', html)
        self.client.post(reverse('dashboard:product_edit', args=[p.pk]),
                         self.payload(p, enabled_S=None, enabled_L=None))   # sizes S/L off again
        self.assertNotIn('Large', Client().get(reverse('products:menu')).content.decode())

    def test_editing_recipe_changes_inventory_consumption(self):
        self.login(self.admin)
        p = self.latte_m.product
        self.client.post(reverse('dashboard:product_edit', args=[p.pk]),
                         self.payload(p, **{f'recipe_M_{self.ing("Milk")}': '180'}))
        self.buy()
        self.assertEqual(self.stock('Milk'), Decimal('9820.00'))

    def test_clearing_ingredient_removes_it_from_recipe(self):
        self.login(self.admin)
        p = Product.objects.get(name='Espresso')
        self.client.post(reverse('dashboard:product_edit', args=[p.pk]), self.payload(p, **{f'recipe_M_{self.ing("Coffee")}': ''}))
        self.assertFalse(p.variants.get(size='M').recipe.filter(ingredient__name='Coffee').exists())

    def test_image_upload_and_rejection_of_non_images(self):
        with tempfile.TemporaryDirectory() as tmp, override_settings(MEDIA_ROOT=tmp):
            self.login(self.admin)
            p = self.latte_m.product
            r = self.client.post(reverse('dashboard:product_edit', args=[p.pk]), {**self.payload(p), 'image': png()})
            self.assertRedirects(r, reverse('dashboard:products'))
            p.refresh_from_db()
            self.assertTrue(p.image.name.startswith('products/'))
            self.assertContains(Client().get(reverse('products:menu')), p.image.url)
            bad = SimpleUploadedFile('evil.png', b'<?php echo 1; ?>', content_type='image/png')
            r = self.client.post(reverse('dashboard:product_edit', args=[p.pk]), {**self.payload(p), 'image': bad})
            self.assertEqual(r.status_code, 200)

    def test_toggle_active_and_available(self):
        self.login(self.admin)
        pk = self.latte_m.product_id
        self.client.post(reverse('dashboard:product_toggle', args=[pk]), {'field': 'is_active'})
        self.assertNotContains(Client().get(reverse('products:menu')), 'Latte')
        self.client.post(reverse('dashboard:product_toggle', args=[pk]), {'field': 'is_active'})
        self.client.post(reverse('dashboard:product_toggle', args=[pk]), {'field': 'is_available'})
        self.assertContains(Client().get(reverse('products:menu')), 'Sold out')
        r = Client().post(reverse('orders:cart_add'), {'variant_id': self.latte_m.pk}, HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.assertEqual(r.status_code, 400)

    def test_toggle_rejects_unknown_field(self):
        self.login(self.admin)
        pk = self.latte_m.product_id
        self.client.post(reverse('dashboard:product_toggle', args=[pk]), {'field': 'slug'})
        self.assertEqual(Product.objects.get(pk=pk).slug, 'latte')

    def test_delete_blocked_when_product_has_orders(self):
        self.buy()
        self.login(self.admin)
        self.client.post(reverse('dashboard:product_delete', args=[self.latte_m.product_id]))
        self.assertTrue(Product.objects.filter(name='Latte').exists())

    def test_delete_allowed_when_never_ordered(self):
        self.login(self.admin)
        pk = Product.objects.get(name='Cappuccino').pk
        self.client.post(reverse('dashboard:product_delete', args=[pk]))
        self.assertFalse(Product.objects.filter(pk=pk).exists())


class InventoryManagementTests(DashboardTestCase):
    def setUp(self):
        super().setUp()
        self.milk = Inventory.objects.get(ingredient__name='Milk')
        self.login(self.admin)

    def post(self, name, **data):
        return self.client.post(reverse(f'dashboard:inventory_{name}', args=[self.milk.pk]), data, follow=True)

    def test_refill_updates_stock_and_writes_history(self):
        self.post('refill', amount='500', note='Delivery')
        self.assertEqual(self.stock('Milk'), Decimal('10500.00'))
        t = InventoryTransaction.objects.filter(reason='refill').get()
        self.assertEqual((t.change, t.balance_after, t.performed_by, t.note),
                         (Decimal('500.00'), Decimal('10500.00'), self.admin, 'Delivery'))

    def test_adjust_sets_exact_value_and_requires_note(self):
        self.post('adjust', quantity='9000', note='')
        self.assertEqual(self.stock('Milk'), Decimal('10000.00'))
        self.post('adjust', quantity='9000', note='Counted after spill')
        self.assertEqual(self.stock('Milk'), Decimal('9000.00'))
        t = InventoryTransaction.objects.get(reason='adjustment')
        self.assertEqual(t.change, Decimal('-1000.00'))
        self.post('adjust', quantity='9000', note='same again')                 # unchanged -> rejected
        self.assertEqual(InventoryTransaction.objects.filter(reason='adjustment').count(), 1)
        self.post('adjust', quantity='0', note='Empty tank')                    # zero allowed
        self.assertEqual(self.stock('Milk'), Decimal('0.00'))

    def test_invalid_amounts_rejected_without_changing_stock(self):
        for bad in ('abc', '-5', '0', '', 'nan', 'Infinity', '1e400', '99999999999999'):
            self.post('refill', amount=bad)
        for bad in ('-1', 'abc', 'nan'):
            self.post('adjust', quantity=bad, note='x')
        self.assertEqual(self.stock('Milk'), Decimal('10000.00'))
        self.assertEqual(InventoryTransaction.objects.exclude(reason='initial').count(), 0)

    def test_threshold_update_and_validation(self):
        self.post('threshold', threshold='3000')
        self.milk.refresh_from_db()
        self.assertEqual(self.milk.min_threshold, Decimal('3000.00'))
        self.post('threshold', threshold='-1')
        self.milk.refresh_from_db()
        self.assertEqual(self.milk.min_threshold, Decimal('3000.00'))

    def test_low_stock_notification_on_dashboard_pages(self):
        self.assertNotContains(self.client.get(reverse('dashboard:index')), 'Low stock:')
        self.post('adjust', quantity='1500', note='Low test')                   # threshold is 2000
        for name in ('dashboard:index', 'dashboard:orders', 'dashboard:inventory'):
            self.assertContains(self.client.get(reverse(name)), 'Low stock:')
        self.assertContains(self.client.get(reverse('dashboard:inventory')), 'Low stock</span>')
        self.post('refill', amount='5000', note='Restocked')
        self.assertNotContains(self.client.get(reverse('dashboard:index')), 'Low stock:')

    def test_history_page_filters(self):
        self.post('refill', amount='10', note='r')
        self.post('adjust', quantity='5', note='a')
        r = self.client.get(reverse('dashboard:inventory_history') + '?reason=refill')
        self.assertContains(r, 'Refill')
        self.assertNotContains(r, 'Manual adjustment</td>')
        r = self.client.get(reverse('dashboard:inventory_history') + f'?ingredient={self.milk.ingredient_id}')
        self.assertContains(r, 'Milk')

    def test_history_balances_reconcile_with_orders(self):
        self.buy(qty=2)
        self.post('refill', amount='100', note='r')
        total = sum(t.change for t in InventoryTransaction.objects.filter(inventory=self.milk))
        self.assertEqual(total, self.stock('Milk'))
        self.assertEqual(self.stock('Milk'), Decimal('9800.00'))              # 10000 - 300 + 100

    def test_refill_cannot_exceed_maximum(self):
        self.post('refill', amount='9999999999')
        self.assertEqual(self.stock('Milk'), Decimal('10000.00'))


class OrdersAndReportsTests(DashboardTestCase):
    def setUp(self):
        super().setUp()
        self.espresso_m = ProductVariant.objects.get(product__name='Espresso', size='M')

    def test_orders_list_shows_required_columns_and_filters(self):
        o1 = self.buy(self.latte_m, 2)
        o2 = self.buy(self.espresso_m, 1, method='cash')
        Order.objects.filter(pk=o2.pk).update(status=Order.Status.CANCELLED)
        self.login(self.admin)
        url = reverse('dashboard:orders')
        r = self.client.get(url)
        for text in (o1.number, o2.number, '2× Latte', '€5.00', 'Card', 'Cash', 'Completed', 'Cancelled'):
            self.assertContains(r, text)
        self.assertNotContains(self.client.get(url + '?status=completed'), o2.number)
        self.assertContains(self.client.get(url + '?status=cancelled'), o2.number)
        r = self.client.get(url + f'?q={o1.number}')
        self.assertContains(r, o1.number)
        self.assertNotContains(r, o2.number)
        today = timezone.localdate()
        self.assertContains(self.client.get(url + f'?date_from={today}&date_to={today}'), o1.number)
        tomorrow = today + timedelta(days=1)
        self.assertNotContains(self.client.get(url + f'?date_from={tomorrow}'), o1.number)
        self.assertContains(self.client.get(url + '?date_from=garbage'), 'check the filter')

    def test_order_detail_shows_items_payment_and_stock_movements(self):
        order = self.buy(self.latte_m, 1, method='cash')
        self.login(self.admin)
        r = self.client.get(reverse('dashboard:order_detail', args=[order.pk]))
        for text in ('Latte', 'Medium', '€2.50', 'Cash', 'Milk', '-150'):
            self.assertContains(r, text)
        self.assertEqual(self.client.get(reverse('dashboard:order_detail', args=[99999])).status_code, 404)

    def test_revenue_summary_counts_only_completed_orders(self):
        self.buy(self.latte_m, 2)                 # 5.00
        self.buy(self.espresso_m, 1)              # 1.50
        cancelled = self.buy(self.latte_m, 1)     # 2.50, then cancelled
        Order.objects.filter(pk=cancelled.pk).update(status=Order.Status.CANCELLED)
        s = reports.revenue_summary()
        self.assertEqual(s['all'], {'revenue': Decimal('6.50'), 'orders': 2})
        self.assertEqual(s['today'], s['all'])
        self.assertEqual(s['week'], s['all'])
        self.assertEqual(s['month'], s['all'])

    def test_period_boundaries(self):
        old = self.buy(self.latte_m)
        today = timezone.localdate()
        first_prev_month = (today.replace(day=1) - timedelta(days=1)).replace(day=1)
        Order.objects.filter(pk=old.pk).update(created_at=reports._day_start(first_prev_month) + timedelta(hours=12))
        self.buy(self.espresso_m)
        s = reports.revenue_summary()
        self.assertEqual(s['all']['revenue'], Decimal('4.00'))
        self.assertEqual(s['month']['revenue'], Decimal('1.50'))
        self.assertEqual(s['today']['revenue'], Decimal('1.50'))
        months = reports.revenue_series('month', 6)
        self.assertEqual([m['total'] for m in months][-2:], [Decimal('2.50'), Decimal('1.50')])

    def test_series_are_zero_filled_with_bar_heights(self):
        self.buy(self.latte_m, 2)
        for gran, n in (('day', 14), ('week', 8), ('month', 6)):
            series = reports.revenue_series(gran, n)
            self.assertEqual(len(series), n)
            self.assertEqual(series[-1]['total'], Decimal('5.00'))
            self.assertEqual(series[-1]['pct'], 100)
            self.assertTrue(all(s['total'] == 0 and s['pct'] == 0 for s in series[:-1]))

    def test_product_sales_and_popularity(self):
        self.buy(self.latte_m, 3)
        self.buy(self.espresso_m, 5)
        rows = reports.product_sales()
        self.assertEqual([(r['product_name'], r['units'], r['revenue']) for r in rows],
                         [('Espresso', 5, Decimal('7.50')), ('Latte', 3, Decimal('7.50'))])
        self.assertEqual(sum(r['share'] for r in rows), 100)
        self.login(self.admin)
        r = self.client.get(reverse('dashboard:reports') + '?period=today')
        self.assertContains(r, '5 sold')
        self.assertContains(r, '€15.00')

    def test_sales_history_uses_purchase_time_prices(self):
        self.buy(self.latte_m, 2)
        ProductVariant.objects.filter(pk=self.latte_m.pk).update(price='9.99')
        self.assertEqual(reports.revenue_summary()['all']['revenue'], Decimal('5.00'))

    def test_reports_page_and_overview_render_with_data_and_without(self):
        self.login(self.admin)
        for name in ('dashboard:reports', 'dashboard:index'):
            self.assertEqual(self.client.get(reverse(name)).status_code, 200)
        self.buy(self.latte_m)
        r = self.client.get(reverse('dashboard:index'))
        self.assertContains(r, '€2.50')
        self.assertContains(r, 'Recent transactions')
        self.assertContains(r, 'Ingredients')
        self.assertEqual(self.client.get(reverse('dashboard:reports') + '?period=bogus').status_code, 200)


class StaffSessionTests(DashboardTestCase):
    def login_via_form(self, user='boss'):
        return self.client.post(reverse('accounts:login'), {'username': user, 'password': PW})

    def test_staff_session_ends_when_browser_closes(self):
        self.login_via_form()
        self.assertTrue(self.client.session.get_expire_at_browser_close())

    def test_idle_staff_is_logged_out(self):
        self.login_via_form()
        self.assertEqual(self.client.get(reverse('dashboard:index')).status_code, 200)
        session = self.client.session
        session[LAST_ACTIVITY_KEY] = int(time.time()) - 1800 - 5
        session.save()
        r = self.client.get(reverse('dashboard:index'))
        self.assertEqual(r.status_code, 302)
        self.assertTrue(r.headers['Location'].startswith('/accounts/login/'))

    def test_active_staff_stays_logged_in(self):
        self.login_via_form()
        session = self.client.session
        session[LAST_ACTIVITY_KEY] = int(time.time()) - 600
        session.save()
        self.assertEqual(self.client.get(reverse('dashboard:index')).status_code, 200)

    @override_settings(STAFF_IDLE_TIMEOUT_SECONDS=60)
    def test_timeout_is_configurable(self):
        self.login_via_form()
        session = self.client.session
        session[LAST_ACTIVITY_KEY] = int(time.time()) - 120
        session.save()
        self.assertEqual(self.client.get(reverse('dashboard:index')).status_code, 302)

    def test_customer_cart_sessions_are_not_affected(self):
        shopper = Client()
        shopper.post(reverse('orders:cart_add'), {'variant_id': self.latte_m.pk})
        self.assertFalse(shopper.session.get_expire_at_browser_close())
        self.assertNotIn(LAST_ACTIVITY_KEY, shopper.session)
        self.assertContains(shopper.get(reverse('orders:cart')), 'Latte')


class UserManagementTests(DashboardTestCase):
    def test_admin_creates_administrator(self):
        self.login(self.admin)
        r = self.client.post(reverse('accounts:user_create'), {
            'username': 'barista', 'email': 'b@example.com', 'password1': 'Another-long-pass-9', 'password2': 'Another-long-pass-9'})
        self.assertRedirects(r, reverse('accounts:users'))
        u = User.objects.get(username='barista')
        self.assertTrue(u.is_staff)
        self.assertFalse(u.is_superuser)
        self.assertTrue(u.groups.filter(name='Administrators').exists())
        self.client.logout()
        self.assertTrue(self.client.login(username='barista', password='Another-long-pass-9'))
        self.assertEqual(self.client.get(reverse('dashboard:products')).status_code, 200)

    def test_weak_or_mismatched_password_rejected(self):
        self.login(self.admin)
        for p1, p2 in (('12345678', '12345678'), ('short1', 'short1'), ('Another-long-pass-9', 'different-long-pass-9')):
            r = self.client.post(reverse('accounts:user_create'), {'username': 'x', 'password1': p1, 'password2': p2})
            self.assertEqual(r.status_code, 200)
        self.assertFalse(User.objects.filter(username='x').exists())

    def test_deactivation_rules(self):
        self.login(self.admin)
        self.client.post(reverse('accounts:user_toggle', args=[self.admin.pk]))              # self
        self.admin.refresh_from_db()
        self.assertTrue(self.admin.is_active)
        self.assertEqual(self.client.post(reverse('accounts:user_toggle', args=[self.owner.pk])).status_code, 403)
        self.owner.refresh_from_db()
        self.assertTrue(self.owner.is_active)
        self.login(self.owner)
        self.client.post(reverse('accounts:user_toggle', args=[self.admin.pk]))
        self.admin.refresh_from_db()
        self.assertFalse(self.admin.is_active)
        r = Client().post(reverse('accounts:login'), {'username': 'boss', 'password': PW})
        self.assertContains(r, 'Incorrect username or password')

    def test_user_pages_require_permission(self):
        self.login(self.limited)
        self.assertEqual(self.client.get(reverse('accounts:users')).status_code, 403)
        self.assertEqual(self.client.post(reverse('accounts:user_toggle', args=[self.admin.pk])).status_code, 403)
