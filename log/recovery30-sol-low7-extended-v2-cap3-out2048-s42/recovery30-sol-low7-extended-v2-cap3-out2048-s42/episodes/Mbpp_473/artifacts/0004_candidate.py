def tuple_intersection(list1, list2):
    set1 = set(tuple(sorted(t)) for t in list1)
    set2 = set(tuple(sorted(t)) for t in list2)
    intersection = set1.intersection(set2)
    return intersection

# Test the function
assert tuple_intersection([(3, 4), (5, 6), (9, 10), (4, 5)], [(5, 4), (3, 4), (6, 5), (9, 11)]) == {(4, 5), (3, 4), (5, 6)}