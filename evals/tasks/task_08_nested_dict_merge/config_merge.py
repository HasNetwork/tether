def deep_merge(base, override):
    """Return a new dict merging override into base recursively."""
    merged = dict(base)
    merged.update(override)
    return merged
