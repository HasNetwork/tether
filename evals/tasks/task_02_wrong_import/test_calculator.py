from calculator import bounded_sum


def test_bounded_sum_in_range():
    assert bounded_sum(10, 20) == 30


def test_bounded_sum_upper_bound():
    assert bounded_sum(80, 50, low=0, high=100) == 100


def test_bounded_sum_lower_bound():
    assert bounded_sum(-10, -5, low=0, high=100) == 0
