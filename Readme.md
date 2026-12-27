# Coffee Shop

A coffee shop web application built with Django and PostgreSQL. Customers order from an
online menu, and staff manage products, ingredients, orders and sales from a private dashboard.

It grew out of a command-line coffee-machine program: the original recipes, stock checks and
coin handling now run as database-backed business rules.

## Features

**Shop**
- Menu with product sizes, shopping cart and checkout
- Simulated cash payment (coin entry with change) or card payment. No real money is processed.

**Staff dashboard**
- Product, size and price management
- Ingredient stock with refills, adjustments, low-stock warnings and history
- Order list, order details and sales reports
- Administrator accounts with permission checks and an idle timeout

**Order safety**
- Each order runs in one database transaction with locked stock rows
- Prices, availability and stock are re-checked on the server at checkout
- Ingredients are deducted only after payment is accepted

## How it works

### System overview

```mermaid
flowchart TD
    customer([Customer]) --> shop[Shop pages<br/>menu, cart, checkout]
    staff([Staff]) --> login[Staff login<br/>and permission checks]
    login --> dash[Staff dashboard]

    subgraph django [Django application]
        shop
        login
        dash
        shop --> orders[orders<br/>cart, payment, reports]
        dash --> orders
        shop --> products[products<br/>menu, sizes, recipes]
        dash --> products
        dash --> inventory[inventory<br/>stock and history]
        orders --> inventory
    end

    orders --> db[(PostgreSQL)]
    products --> db
    inventory --> db
```

### Placing an order

```mermaid
flowchart TD
    start([Customer confirms checkout]) --> items{Items still<br/>available?}
    items -- No --> stop[Show a message<br/>nothing is saved]
    items -- Yes --> lock[Calculate total<br/>and lock stock rows]
    lock --> stock{Enough<br/>ingredients?}
    stock -- No --> stop
    stock -- Yes --> pay{Payment<br/>covers total?}
    pay -- No --> stop
    pay -- Yes --> save[Save order and payment<br/>deduct ingredients]
    save --> done([Show confirmation and change])
```

## Tech stack

Python, Django, PostgreSQL, HTML, CSS and JavaScript

## Run it locally

You need Python 3.12 or newer and PostgreSQL.

1. Get the code and install the dependencies:

   ```bash
   git clone https://github.com/Birhanegeb/coffee-shop.git
   cd coffee-shop
   python3 -m venv venv
   source venv/bin/activate
   pip install -r requirements.txt
   ```

2. Create the database. `CREATEDB` lets the tests create their own temporary database.

   ```bash
   sudo -u postgres psql -c "CREATE ROLE coffee_admin LOGIN PASSWORD 'choose-a-password' CREATEDB;"
   sudo -u postgres psql -c "CREATE DATABASE coffee_shop OWNER coffee_admin;"
   ```

3. Create your settings file:

   ```bash
   cp .env.example .env
   python -c "import secrets; print(secrets.token_urlsafe(50))"
   ```

   In `.env`, set `DJANGO_SECRET_KEY` to the generated value and `DB_PASSWORD` to the
   password you chose. Never commit `.env`.

4. Create the tables, sample menu and your admin account:

   ```bash
   python manage.py migrate
   python manage.py seed_initial_data
   python manage.py createsuperuser
   ```

5. Start the site:

   ```bash
   python manage.py runserver
   ```

- Shop: http://localhost:8000
- Staff login: http://localhost:8000/accounts/login/

## Tests

```bash
python manage.py test
```

## Project structure

| Folder | Purpose |
| --- | --- |
| `accounts/` | Staff login, roles and session timeout |
| `products/` | Menu, sizes, recipes and sample data |
| `orders/` | Cart, checkout, payments and sales reports |
| `inventory/` | Ingredient stock and transaction history |
| `dashboard/` | Staff dashboard |
| `config/` | Django settings and URLs |
