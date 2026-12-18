def dict_filter(dictionary, n):
    return {key: value for key, value in dictionary.items() if value >= n}