def has_overlap(intervals):
    """Return True if any two (start, end) intervals overlap. Touching endpoints do not overlap."""
    for i in range(len(intervals)):
        for j in range(i + 1, len(intervals)):
            s1, e1 = intervals[i]
            s2, e2 = intervals[j]
            if s1 <= e2 and s2 <= e1:
                return True
    return False
