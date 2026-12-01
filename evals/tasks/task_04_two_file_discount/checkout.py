from pricing import apply_discount


def calculate_total(prices, discount_percent=0, tax_rate=0.1):
    subtotal = sum(prices)
    discounted = apply_discount(subtotal, discount_percent)
    total = discounted * (1 + tax_rate)
    return round(total, 2)
