from decimal import Decimal

from django import forms
from django.db import transaction

from inventory.models import Ingredient
from products.models import Product, ProductRecipe, ProductVariant

SIZES = [(code, label) for code, label in ProductVariant.Size.choices]
MAX_IMAGE_BYTES = 5 * 1024 * 1024


class ProductEditForm(forms.ModelForm):
    """Product details + per-size price, availability and recipe in one form."""

    MAIN = ('name', 'category', 'description', 'image', 'is_active', 'is_available',
            'is_featured', 'sort_order')

    class Meta:
        model = Product
        fields = ['name', 'category', 'description', 'image', 'is_active', 'is_available',
                  'is_featured', 'sort_order']
        widgets = {'description': forms.Textarea(attrs={'rows': 3})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.ingredients = list(Ingredient.objects.order_by('name'))
        existing = {}
        if self.instance.pk:
            existing = {v.size: v for v in self.instance.variants.prefetch_related('recipe')}

        self.size_rows = []
        for code, label in SIZES:
            variant = existing.get(code)
            recipe = {r.ingredient_id: r.quantity for r in variant.recipe.all()} if variant else {}
            self.fields[f'enabled_{code}'] = forms.BooleanField(
                required=False, initial=bool(variant and variant.is_enabled))
            self.fields[f'price_{code}'] = forms.DecimalField(
                required=False, min_value=Decimal('0.01'), max_digits=8, decimal_places=2,
                initial=variant.price if variant else None)
            row = {'code': code, 'label': label, 'enabled': self[f'enabled_{code}'],
                   'price': self[f'price_{code}'], 'recipe': []}
            for ing in self.ingredients:
                name = f'recipe_{code}_{ing.pk}'
                self.fields[name] = forms.DecimalField(
                    required=False, min_value=Decimal('0'), max_digits=10, decimal_places=2,
                    initial=recipe.get(ing.pk))
                row['recipe'].append((ing, self[name]))
            self.size_rows.append(row)

    @property
    def main_fields(self):
        return [self[name] for name in self.MAIN]

    def clean_image(self):
        image = self.cleaned_data.get('image')
        if image and hasattr(image, 'size') and image.size > MAX_IMAGE_BYTES:
            raise forms.ValidationError('Image is too large (max 5 MB).')
        return image

    def _recipe_for(self, code):
        out = {}
        for ing in self.ingredients:
            qty = self.cleaned_data.get(f'recipe_{code}_{ing.pk}')
            if qty and qty > 0:
                out[ing.pk] = qty
        return out

    def clean(self):
        data = super().clean()
        any_enabled = False
        for code, label in SIZES:
            if not data.get(f'enabled_{code}'):
                continue
            any_enabled = True
            if not data.get(f'price_{code}'):
                self.add_error(f'price_{code}', f'Set a price for {label}.')
            if not self._recipe_for(code):
                self.add_error(None, f'{label}: enter at least one ingredient amount.')
        if not any_enabled and not self.errors:
            raise forms.ValidationError('Enable at least one size.')
        return data

    @transaction.atomic
    def save(self, commit=True):
        product = super().save(commit=True)
        for code, _label in SIZES:
            enabled = self.cleaned_data.get(f'enabled_{code}')
            price = self.cleaned_data.get(f'price_{code}')
            variant = ProductVariant.objects.filter(product=product, size=code).first()
            if variant is None:
                if not (enabled or price):
                    continue  # size never used
                variant = ProductVariant.objects.create(
                    product=product, size=code, price=price or Decimal('0.01'), is_enabled=bool(enabled))
            else:
                variant.is_enabled = bool(enabled)
                if price:
                    variant.price = price
                variant.save()
            wanted = self._recipe_for(code)
            variant.recipe.exclude(ingredient_id__in=wanted.keys()).delete()
            for ing_id, qty in wanted.items():
                ProductRecipe.objects.update_or_create(
                    variant=variant, ingredient_id=ing_id, defaults={'quantity': qty})
        return product


class OrderFilterForm(forms.Form):
    q = forms.CharField(required=False)
    status = forms.ChoiceField(required=False)
    date_from = forms.DateField(required=False)
    date_to = forms.DateField(required=False)

    def __init__(self, *args, **kwargs):
        from orders.models import Order
        super().__init__(*args, **kwargs)
        self.fields['status'].choices = [('', 'All statuses')] + list(Order.Status.choices)
