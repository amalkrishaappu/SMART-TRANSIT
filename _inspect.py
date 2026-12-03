import os
import sqlite3

import django

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "smart_transit.settings")
os.environ.setdefault("DB_ENGINE", "sqlite")
django.setup()

from django.apps import apps

print("APPS")
for app in apps.get_app_configs():
    print("-", app.name, app.label)

try:
    print("TRACKING MODELS", list(apps.get_app_config("tracking").get_models()))
except Exception as exc:
    print("TRACKING ERR", type(exc).__name__, exc)

conn = sqlite3.connect("db.sqlite3")
rows = conn.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name").fetchall()
print("TABLES")
for row in rows:
    print(row[0])
