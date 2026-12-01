def parse_config(text):
    """Parse 'key = value' lines into a dict, ignoring blank lines and # comments."""
    result = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        key, value = line.split("=")
        result[key] = value
    return result
