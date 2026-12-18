def extract_even(nested_tuple):
    def is_even(x):
        return x % 2 == 0

    def filter_even(t):
        if isinstance(t, tuple):
            return tuple(filter_even(item) for item in t if is_even(item))
        return t

    return filter_even(nested_tuple)