from cart import add_item


def test_independent_carts():
    first = add_item("apple")
    second = add_item("banana")
    assert first == ["apple"]
    assert second == ["banana"]


def test_existing_cart():
    existing = ["milk"]
    result = add_item("bread", existing)
    assert result == ["milk", "bread"]
