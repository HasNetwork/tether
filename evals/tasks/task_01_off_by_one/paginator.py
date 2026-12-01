def get_page(items, page, page_size):
    """Return a slice of items for the given 1-based page number."""
    if page < 1 or page_size < 1:
        raise ValueError("page and page_size must be positive")
    start = page * page_size
    end = start + page_size
    return items[start:end]
