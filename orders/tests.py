import io
from decimal import Decimal

from django.core.management import call_command
from django.test import Client, TestCase
from django.urls import reverse

from inventory.models import Inventory, InventoryTransaction
from orders.models import Order
from products.models import Product, ProductVariant


class ShopTestCase(TestCase):
    def setUp(self):
        call_command('seed_initial_data', stdout=io.StringIO())
        self.latte_m = self.variant('Latte', 'M')

    @staticmethod
    def variant(name, size):
        return ProductVariant.objects.get(product__name=name, size=size)

    def stock(self, name):
        return Inventory.objects.get(ingredient__name=name).quantity

    def add(self, variant, qty=1, **extra):
        return self.client.post(reverse('orders:cart_add'),
                                {'variant_id': variant.pk, 'quantity': qty}, **extra)

    @staticmethod
    def coins(**counts):
        return {f'coin_{k[1:]}': v for k, v in counts.items()}  # c200=1 -> coin_200=1


class CatalogueTests(ShopTestCase):
    def test_home_and_menu_render_prices_from_database(self):
        for name in ('products:home', 'products:menu'):
            r = self.client.get(reverse(name))
            self.assertContains(r, 'Espresso')
            self.assertContains(r, '€1.50')
            self.assertContains(r, '€3.00')

    def test_single_enabled_size_shows_no_selector(self):
        r = self.client.get(reverse('products:menu'))
        self.assertNotContains(r, 'name="variant_id" value="%d" data-price' % self.latte_m.pk)
        self.assertNotContains(r, 'class="sizes"')

    def test_selector_shows_only_enabled_sizes_with_prices(self):
        ProductVariant.objects.filter(product__name='Latte', size='S').update(is_enabled=True, price='2.00')
        ProductVariant.objects.filter(product__name='Latte', size='L').update(is_enabled=True, price='3.20')
        html = self.client.get(reverse('products:menu')).content.decode()
        self.assertIn('class="sizes"', html)
        self.assertIn('€2.00', html)
        self.assertIn('€3.20', html)
        self.assertIn('from', html)
        # Espresso still has one enabled size -> exactly one selector on the page
        self.assertEqual(html.count('class="sizes"'), 1)

    def test_disabled_size_not_displayed(self):
        ProductVariant.objects.filter(product__name='Latte', size='S').update(is_enabled=True, price='2.00')
        html = self.client.get(reverse('products:menu')).content.decode()
        self.assertNotIn('Large', html)

    def test_inactive_product_hidden(self):
        Product.objects.filter(name='Latte').update(is_active=False)
        self.assertNotContains(self.client.get(reverse('products:menu')), 'Latte')

    def test_sold_out_marked_when_ingredient_missing(self):
        Inventory.objects.filter(ingredient__name='Milk').update(quantity=10)
        r = self.client.get(reverse('products:menu'))
        self.assertContains(r, 'Sold out')


class CartTests(ShopTestCase):
    def test_add_requires_size_when_missing(self):
        r = self.client.post(reverse('orders:cart_add'), {})
        self.assertEqual(r.status_code, 302)
        r = self.client.post(reverse('orders:cart_add'), {}, HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.assertEqual(r.status_code, 400)
        self.assertIn('select a size', r.json()['message'])

    def test_add_disabled_or_unknown_variant_rejected(self):
        small = self.variant('Latte', 'S')  # seeded disabled
        self.assertEqual(self.add(small, HTTP_X_REQUESTED_WITH='XMLHttpRequest').status_code, 400)
        r = self.client.post(reverse('orders:cart_add'), {'variant_id': 99999},
                             HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.assertEqual(r.status_code, 400)

    def test_add_update_remove_and_totals(self):
        espresso = self.variant('Espresso', 'M')
        self.add(self.latte_m, 2)
        self.add(espresso, 1)
        r = self.client.get(reverse('orders:cart'))
        self.assertContains(r, '€6.50')  # 2*2.50 + 1.50
        self.client.post(reverse('orders:cart_update'), {'variant_id': espresso.pk, 'action': 'inc'})
        self.assertContains(self.client.get(reverse('orders:cart')), '€8.00')
        self.client.post(reverse('orders:cart_update'), {'variant_id': espresso.pk, 'action': 'dec'})
        self.client.post(reverse('orders:cart_update'), {'variant_id': espresso.pk, 'action': 'dec'})
        self.assertNotContains(self.client.get(reverse('orders:cart')), 'Espresso')
        self.client.post(reverse('orders:cart_remove'), {'variant_id': self.latte_m.pk})
        self.assertContains(self.client.get(reverse('orders:cart')), 'cart is empty')

    def test_size_price_is_used_in_cart(self):
        ProductVariant.objects.filter(product__name='Latte', size='L').update(is_enabled=True, price='3.40')
        self.add(self.variant('Latte', 'L'))
        self.assertContains(self.client.get(reverse('orders:cart')), '€3.40')

    def test_admin_price_change_applies_to_cart_immediately(self):
        self.add(self.latte_m)
        ProductVariant.objects.filter(pk=self.latte_m.pk).update(price='2.80')
        self.assertContains(self.client.get(reverse('orders:cart')), '€2.80')

    def test_client_cannot_inject_price(self):
        self.client.post(reverse('orders:cart_add'),
                         {'variant_id': self.latte_m.pk, 'price': '0.01', 'unit_price': '0.01'})
        self.assertContains(self.client.get(reverse('orders:cart')), '€2.50')

    def test_cannot_add_sold_out_drink(self):
        Inventory.objects.filter(ingredient__name='Milk').update(quantity=10)
        r = self.add(self.latte_m, HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.assertEqual(r.status_code, 400)
        self.assertIn('sold out', r.json()['message'])

    def test_cart_badge_count(self):
        self.add(self.latte_m, 3)
        self.assertEqual(self.client.get(reverse('products:menu')).context['cart_count'], 3)


class CheckoutTests(ShopTestCase):
    def pay(self, **coins):
        return self.client.post(reverse('orders:checkout'), self.coins(**coins))

    def test_empty_cart_redirects(self):
        self.assertRedirects(self.client.get(reverse('orders:checkout')), reverse('orders:cart'))

    def test_successful_order_with_change(self):
        self.add(self.latte_m, 2)                                 # €5.00
        r = self.pay(c200=2, c100=1)                              # €5.00 exact -> use more below
        order = Order.objects.get()
        self.assertRedirects(r, reverse('orders:confirmation', args=[order.number]))
        self.assertEqual(order.status, Order.Status.COMPLETED)
        self.assertEqual(order.total, Decimal('5.00'))
        self.assertEqual(order.payment.change_returned, Decimal('0.00'))

    def test_change_calculation(self):
        self.add(self.variant('Espresso', 'M'))                   # €1.50
        self.pay(c200=1)                                          # €2.00 -> change €0.50
        p = Order.objects.get().payment
        self.assertEqual(p.amount_received, Decimal('2.00'))
        self.assertEqual(p.change_returned, Decimal('0.50'))

    def test_all_coin_denominations_sum(self):
        self.add(self.variant('Espresso', 'M'))
        self.pay(c200=1, c100=1, c50=1, c20=1, c10=1, c5=1, c2=1, c1=1)   # €3.88
        p = Order.objects.get().payment
        self.assertEqual(p.amount_received, Decimal('3.88'))
        self.assertEqual(p.change_returned, Decimal('2.38'))

    def test_insufficient_payment_rejected_and_nothing_changes(self):
        self.add(self.latte_m)                                    # €2.50
        before = {i.ingredient.name: i.quantity for i in Inventory.objects.select_related('ingredient')}
        r = self.pay(c100=2)                                      # €2.00
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'not enough money')
        self.assertEqual(Order.objects.count(), 0)
        after = {i.ingredient.name: i.quantity for i in Inventory.objects.select_related('ingredient')}
        self.assertEqual(before, after)
        self.assertEqual(InventoryTransaction.objects.filter(reason='order').count(), 0)
        # customer can retry with the cart intact
        self.assertContains(self.client.get(reverse('orders:cart')), 'Latte')
        self.pay(c200=1, c50=1)
        self.assertEqual(Order.objects.count(), 1)

    def test_invalid_coin_input_rejected(self):
        self.add(self.latte_m)
        for bad in ('abc', '-1', '1.5', '100000'):
            r = self.client.post(reverse('orders:checkout'), {'coin_200': bad})
            self.assertContains(r, 'coins')
        self.assertEqual(Order.objects.count(), 0)

    def test_inventory_deducted_and_history_written_after_success(self):
        self.add(self.latte_m, 2)
        self.pay(c200=3)
        self.assertEqual(self.stock('Water'), Decimal('19600.00'))   # 20000 - 2*200
        self.assertEqual(self.stock('Milk'), Decimal('9700.00'))     # 10000 - 2*150
        self.assertEqual(self.stock('Coffee'), Decimal('1952.00'))   # 2000 - 2*24
        txs = InventoryTransaction.objects.filter(reason='order')
        self.assertEqual(txs.count(), 3)
        self.assertTrue(all(t.order_id for t in txs))
        self.assertEqual(txs.get(inventory__ingredient__name='Milk').balance_after, Decimal('9700.00'))

    def test_scaled_recipe_used_for_other_sizes(self):
        ProductVariant.objects.filter(product__name='Latte', size='L').update(is_enabled=True, price='3.40')
        self.add(self.variant('Latte', 'L'))
        self.pay(c200=2)
        self.assertEqual(self.stock('Milk'), Decimal('9812.50'))     # 10000 - 187.5

    def test_insufficient_ingredients_rejected_without_charging(self):
        self.add(self.latte_m)
        Inventory.objects.filter(ingredient__name='Milk').update(quantity=100)   # need 150
        r = self.pay(c200=2, c50=1)
        self.assertContains(r, 'not enough milk')
        self.assertEqual(Order.objects.count(), 0)
        self.assertEqual(self.stock('Milk'), Decimal('100.00'))

    def test_historical_price_retained_after_price_change(self):
        self.add(self.latte_m)
        self.pay(c200=1, c50=1)
        ProductVariant.objects.filter(pk=self.latte_m.pk).update(price='4.00')
        item = Order.objects.get().items.get()
        self.assertEqual(item.unit_price, Decimal('2.50'))
        self.assertEqual(Order.objects.get().total, Decimal('2.50'))
        self.add(self.latte_m)
        self.pay(c200=2, c100=1)
        self.assertEqual(Order.objects.order_by('-id').first().total, Decimal('4.00'))

    def test_confirmation_contents_and_cart_cleared(self):
        self.add(self.latte_m, 2)
        r = self.client.post(reverse('orders:checkout'), self.coins(c200=3), follow=True)
        order = Order.objects.get()
        for text in (order.number, 'Latte', 'Medium', '€5.00', '€1.00', 'Completed'):
            self.assertContains(r, text)
        self.assertContains(self.client.get(reverse('orders:cart')), 'cart is empty')

    def test_confirmation_only_visible_to_the_orderer(self):
        self.add(self.latte_m)
        self.pay(c200=2)
        number = Order.objects.get().number
        self.assertEqual(self.client.get(reverse('orders:confirmation', args=[number])).status_code, 200)
        self.client.cookies.clear()                                # another visitor
        self.assertEqual(self.client.get(reverse('orders:confirmation', args=[number])).status_code, 404)

    def test_item_made_unavailable_blocks_checkout(self):
        self.add(self.latte_m)
        Product.objects.filter(name='Latte').update(is_available=False)
        r = self.client.get(reverse('orders:checkout'))
        self.assertRedirects(r, reverse('orders:cart'))
        r = self.pay(c200=2)
        self.assertEqual(Order.objects.count(), 0)

    def test_second_customer_cannot_buy_the_last_drink(self):
        Inventory.objects.filter(ingredient__name='Milk').update(quantity=150)   # exactly one latte
        other = Client()
        for c in (self.client, other):                  # both carts hold the last latte
            c.post(reverse('orders:cart_add'), {'variant_id': self.latte_m.pk})
        other.post(reverse('orders:checkout'), self.coins(c200=2, c50=1))
        self.assertEqual(self.stock('Milk'), Decimal('0.00'))
        r = self.pay(c200=2, c50=1)
        self.assertContains(r, 'not enough milk')
        self.assertEqual(Order.objects.count(), 1)
        self.assertEqual(self.stock('Milk'), Decimal('0.00'))


class CardPaymentTests(ShopTestCase):
    def pay_card(self, **extra):
        return self.client.post(reverse('orders:checkout'), {'payment_method': 'card', **extra})

    def test_checkout_offers_card_and_cash(self):
        self.add(self.latte_m)
        r = self.client.get(reverse('orders:checkout'))
        self.assertContains(r, 'Pay €2.50 by card')
        self.assertContains(r, 'Pay with coins')
        self.assertContains(r, 'no card details are asked for')

    def test_card_pays_exact_cart_total_in_one_step(self):
        self.add(self.latte_m, 2)
        self.add(self.variant('Espresso', 'M'))
        r = self.pay_card()
        order = Order.objects.get()
        self.assertRedirects(r, reverse('orders:confirmation', args=[order.number]))
        self.assertEqual(order.total, Decimal('6.50'))
        p = order.payment
        self.assertEqual((p.method, p.amount_received, p.change_returned, p.coins),
                         ('card', Decimal('6.50'), Decimal('0.00'), {}))

    def test_card_deducts_inventory_and_writes_history(self):
        self.add(self.latte_m)
        self.pay_card()
        self.assertEqual(self.stock('Milk'), Decimal('9850.00'))
        self.assertEqual(InventoryTransaction.objects.filter(reason='order').count(), 3)

    def test_card_ignores_client_supplied_amounts(self):
        self.add(self.latte_m)
        self.pay_card(amount='0.01', coin_1='1', total='0.01')
        p = Order.objects.get().payment
        self.assertEqual(p.amount_received, Decimal('2.50'))
        self.assertEqual(p.coins, {})

    def test_card_uses_current_database_price(self):
        self.add(self.latte_m)
        ProductVariant.objects.filter(pk=self.latte_m.pk).update(price='2.90')
        self.pay_card()
        self.assertEqual(Order.objects.get().total, Decimal('2.90'))

    def test_card_rejected_when_ingredient_missing(self):
        self.add(self.latte_m)
        Inventory.objects.filter(ingredient__name='Milk').update(quantity=100)
        self.assertContains(self.pay_card(), 'not enough milk')
        self.assertEqual(Order.objects.count(), 0)
        self.assertEqual(self.stock('Milk'), Decimal('100.00'))

    def test_card_with_empty_cart_creates_nothing(self):
        self.pay_card()
        self.assertEqual(Order.objects.count(), 0)

    def test_confirmation_shows_card_and_no_change_row(self):
        self.add(self.latte_m)
        r = self.client.post(reverse('orders:checkout'), {'payment_method': 'card'}, follow=True)
        self.assertContains(r, 'Paid (card)')
        self.assertNotContains(r, 'Change returned')

    def test_unknown_method_falls_back_to_cash_rules(self):
        self.add(self.latte_m)
        r = self.client.post(reverse('orders:checkout'), {'payment_method': 'bitcoin'})
        self.assertContains(r, 'not enough money')
        self.assertEqual(Order.objects.count(), 0)
