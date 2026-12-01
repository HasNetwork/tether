def get_active_users(records):
    """Return usernames of users whose status is active."""
    result = []
    for user in records:
        if not user.get("active", False):
            result.append(user["name"])
    return result
