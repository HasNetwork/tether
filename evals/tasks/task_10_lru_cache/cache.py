class SmallLRUCache:
    """Simple fixed-capacity LRU cache."""

    def __init__(self, capacity):
        self.capacity = capacity
        self.data = {}
        self.order = []  # oldest at index 0, most recent at the end

    def get(self, key):
        if key not in self.data:
            return None
        return self.data[key]

    def put(self, key, value):
        if key in self.data:
            self.data[key] = value
            self.order.remove(key)
            self.order.append(key)
            return

        if len(self.data) >= self.capacity:
            evict_key = self.order.pop()
            del self.data[evict_key]

        self.data[key] = value
        self.order.append(key)
