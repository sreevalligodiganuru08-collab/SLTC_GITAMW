import json

from django.core.serializers.json import DjangoJSONEncoder
from django.db import models


class JSONTextField(models.TextField):
    def from_db_value(self, value, expression, connection):
        return self.to_python(value)

    def to_python(self, value):
        if value is None or isinstance(value, (list, dict)):
            return value
        try:
            return json.loads(value)
        except (TypeError, ValueError):
            return value

    def value_to_string(self, obj):
        # Used by Django serializers (dumpdata). TextField's default is str(), which writes
        # Python repr such as {'a': True}; always write real JSON so loaddata reads it back.
        return json.dumps(self.value_from_object(obj), cls=DjangoJSONEncoder, ensure_ascii=False)

    def get_prep_value(self, value):
        if value is None:
            return None
        if isinstance(value, str):
            try:
                json.loads(value)
                return value
            except ValueError:
                pass
        return json.dumps(value, separators=(",", ":"), cls=DjangoJSONEncoder)
