def average_tuple(tuples):
    return [sum(tup) / len(tup) if tup else None for tup in tuples]