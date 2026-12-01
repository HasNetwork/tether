from math_helper import clamp


def bounded_sum(a, b, low=0, high=100):
    return clamp(a + b, low, high)
