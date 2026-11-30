"""Idempotently apply the Phase 3 changes to config/settings.py.

Run from the project folder:  python scripts/patch_settings_phase3.py
Safe to run twice; it only touches the lines it needs and keeps your other edits.
"""
import pathlib
import re

path = pathlib.Path('config/settings.py')
s = path.read_text()
changes = []

if 'accounts.middleware.StaffSessionMiddleware' not in s:
    s = s.replace("    'django.contrib.auth.middleware.AuthenticationMiddleware',\n",
                  "    'django.contrib.auth.middleware.AuthenticationMiddleware',\n"
                  "    'accounts.middleware.StaffSessionMiddleware',\n")
    changes.append('added StaffSessionMiddleware')

if 'dashboard.context_processors.low_stock' not in s:
    s = s.replace("                'orders.context_processors.shop',",
                  "                'orders.context_processors.shop',\n"
                  "                'dashboard.context_processors.low_stock',")
    changes.append('added low-stock context processor')

for name, value in (('LOGIN_URL', "'accounts:login'"),
                    ('LOGIN_REDIRECT_URL', "'dashboard:index'"),
                    ('LOGOUT_REDIRECT_URL', "'accounts:login'")):
    new, n = re.subn(rf"^{name} = .*$", f"{name} = {value}", s, flags=re.M)
    if n and new != s:
        s = new
        changes.append(f'set {name}')

if 'STAFF_IDLE_TIMEOUT_SECONDS' not in s:
    s += ("\n# Staff sessions end after this many idle seconds (and when the browser closes).\n"
          "STAFF_IDLE_TIMEOUT_SECONDS = int(os.environ.get('STAFF_IDLE_TIMEOUT_SECONDS', '1800'))\n")
    changes.append('added STAFF_IDLE_TIMEOUT_SECONDS')

path.write_text(s)
print('\n'.join(changes) if changes else 'settings.py already up to date')
