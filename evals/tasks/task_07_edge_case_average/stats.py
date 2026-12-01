def moving_average(nums, window):
    """Return list of simple moving averages for each contiguous window."""
    if window <= 0:
        raise ValueError("window must be positive")
    averages = []
    for i in range(len(nums) - window):
        chunk = nums[i : i + window]
        averages.append(sum(chunk) / window)
    return averages
