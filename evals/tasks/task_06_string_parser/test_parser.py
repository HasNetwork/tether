from parser import parse_config


def test_basic_and_whitespace():
    raw = """
    # comment
    host = localhost
    port = 8080
    """
    assert parse_config(raw) == {"host": "localhost", "port": "8080"}


def test_value_with_equals_sign():
    raw = "url = https://example.com?a=1&b=2\ntoken = abc==\n"
    assert parse_config(raw) == {
        "url": "https://example.com?a=1&b=2",
        "token": "abc==",
    }
