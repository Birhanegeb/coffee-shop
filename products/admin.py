from django.contrib import admin

from .models import Category, Product, ProductRecipe, ProductVariant


class RecipeInline(admin.TabularInline):
    model = ProductRecipe
    extra = 0


@admin.register(ProductVariant)
class ProductVariantAdmin(admin.ModelAdmin):
    list_display = ('product', 'size', 'price', 'is_enabled')
    list_filter = ('size', 'is_enabled')
    inlines = [RecipeInline]


class VariantInline(admin.TabularInline):
    model = ProductVariant
    extra = 0


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = ('name', 'category', 'is_active', 'is_available')
    inlines = [VariantInline]


admin.site.register(Category)
