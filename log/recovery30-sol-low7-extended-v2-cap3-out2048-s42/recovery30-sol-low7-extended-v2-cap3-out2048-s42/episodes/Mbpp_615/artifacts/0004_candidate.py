def average_tuple(tuples):
    return [sum(tup) / len(tup) if tup else 0 for tup in tuples]