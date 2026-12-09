"""A bystander module outside INSTALLED_APPS, so it stays on the warm forking path."""


def is_adult(age):
    return age >= 18


def is_senior(age):
    return age >= 65
