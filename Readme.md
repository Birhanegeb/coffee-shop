unzip coffee-shop-phase2.zip && cd coffee-shop

# 1. Python environment
python3 -m venv venv && source venv/bin/activate
pip install -r requirements.txt

# 2. Native PostgreSQL (role needs CREATEDB so the tests can run)
sudo -u postgres psql -c "CREATE ROLE coffee_admin LOGIN PASSWORD 'choose-a-password' CREATEDB;"
sudo -u postgres psql -c "CREATE DATABASE coffee_shop OWNER coffee_admin;"

# 3. Environment file (the zip does not include my .env)
cp .env.example .env
In .env, set DB_PASSWORD to the password you chose and DJANGO_SECRET_KEY to a random value. You can generate one with python -c "import secrets;print(secrets.token_urlsafe(50))"
# 4. Database, data, admin user
python manage.py migrate
python manage.py seed_initial_data
python manage.py createsuperuser

# 5. Run tests, then the site
python manage.py test        # expect: 28 tests, OK
python manage.py runserver   # open http://localhost:8000