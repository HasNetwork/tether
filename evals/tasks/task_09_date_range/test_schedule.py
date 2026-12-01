from schedule import has_overlap


def test_touching_endpoints_do_not_overlap():
    assert has_overlap([(1, 2), (2, 3), (3, 5)]) is False


def test_partial_overlap():
    assert has_overlap([(1, 4), (3, 6)]) is True


def test_contained_interval():
    assert has_overlap([(1, 10), (3, 5)]) is True


def test_empty_or_single():
    assert has_overlap([]) is False
    assert has_overlap([(1, 2)]) is False
