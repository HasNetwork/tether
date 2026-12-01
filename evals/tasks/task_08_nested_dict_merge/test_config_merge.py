from config_merge import deep_merge


def test_nested_merge():
    base = {"db": {"host": "localhost", "port": 5432}, "debug": False}
    override = {"db": {"port": 6432, "ssl": True}}
    result = deep_merge(base, override)
    assert result == {
        "db": {"host": "localhost", "port": 6432, "ssl": True},
        "debug": False,
    }
    # Ensure inputs were not mutated
    assert base["db"] == {"host": "localhost", "port": 5432}


def test_non_dict_override():
    assert deep_merge({"a": {"x": 1}}, {"a": 42}) == {"a": 42}
