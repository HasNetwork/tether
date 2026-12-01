from users import get_active_users


def test_active_users_only():
    data = [
        {"name": "alice", "active": True},
        {"name": "bob", "active": False},
        {"name": "carol", "active": True},
        {"name": "dave"},
    ]
    assert get_active_users(data) == ["alice", "carol"]
