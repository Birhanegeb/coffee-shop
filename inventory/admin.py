from django.contrib import admin

from .models import Ingredient, Inventory, InventoryTransaction

admin.site.register(Ingredient)
admin.site.register(Inventory)


@admin.register(InventoryTransaction)
class InventoryTransactionAdmin(admin.ModelAdmin):
    list_display = ('created_at', 'inventory', 'change', 'balance_after', 'reason', 'order')
    list_filter = ('reason',)
