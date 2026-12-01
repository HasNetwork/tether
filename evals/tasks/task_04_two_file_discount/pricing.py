def apply_discount(subtotal, percent):
    """Apply a percentage discount (0 to 100) to subtotal."""
    if percent < 0 or percent > 100:
        raise ValueError("percent must be between 0 and 100")
    return subtotal - percent
