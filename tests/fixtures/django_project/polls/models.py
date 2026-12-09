"""An app-loaded module: a method-body Mutant is swapped in live, a class-body one runs in a fresh interpreter."""

from django.db import models


class Question(models.Model):
    text = models.CharField(max_length=200)
    votes = models.IntegerField(default=0)

    def is_popular(self):
        return self.votes > 10
