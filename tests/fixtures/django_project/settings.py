"""Minimal Django settings for the fixture project, not a template for a real project."""

import os

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

SECRET_KEY = "fixture-only-not-a-real-secret"
DEBUG = True
USE_TZ = True

INSTALLED_APPS = [
    "django.contrib.contenttypes",
    "django.contrib.auth",
    "polls",
]

DB_DIR = os.environ.get("MUTATE4PY_FIXTURE_DB_DIR", BASE_DIR)

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": os.path.join(DB_DIR, "db.sqlite3"),
        "TEST": {"NAME": os.path.join(DB_DIR, "test_db.sqlite3")},
    }
}
