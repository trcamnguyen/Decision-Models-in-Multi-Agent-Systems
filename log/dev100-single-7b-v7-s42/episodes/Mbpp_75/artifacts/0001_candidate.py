def find_tuples(lst, k):
    return [t for t in lst if all(x % k == 0 for x in t)]