from django.shortcuts import render

from .selectors import active_categories, load_catalogue, popular_products


def home(request):
    products = load_catalogue()
    featured = [p for p in products if p.is_featured] or products
    return render(request, 'customer/home.html', {
        'featured': featured,
        'popular': popular_products(products),
        'categories': active_categories(),
    })


def menu(request):
    slug = request.GET.get('category') or None
    return render(request, 'customer/menu.html', {
        'products': load_catalogue(slug),
        'categories': active_categories(),
        'active_category': slug,
    })
