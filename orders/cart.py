"""Session-based cart. Stores only {variant_id: quantity}; prices are never kept in the session."""
SESSION_KEY = 'cart'
MAX_QTY_PER_LINE = 20


class Cart:
    def __init__(self, session):
        self.session = session
        self.data = dict(session.get(SESSION_KEY, {}))

    def _save(self):
        self.session[SESSION_KEY] = self.data
        self.session.modified = True

    def add(self, variant_id, quantity=1):
        key = str(variant_id)
        self.data[key] = min(self.data.get(key, 0) + quantity, MAX_QTY_PER_LINE)
        self._save()

    def set(self, variant_id, quantity):
        if quantity <= 0:
            return self.remove(variant_id)
        self.data[str(variant_id)] = min(quantity, MAX_QTY_PER_LINE)
        self._save()

    def remove(self, variant_id):
        self.data.pop(str(variant_id), None)
        self._save()

    def clear(self):
        self.data = {}
        self._save()

    def quantity_of(self, variant_id):
        return self.data.get(str(variant_id), 0)

    def items(self):
        out = []
        for key, qty in self.data.items():
            try:
                out.append((int(key), int(qty)))
            except (TypeError, ValueError):
                continue
        return out

    @property
    def count(self):
        return sum(q for _, q in self.items())
