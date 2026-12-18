def count_Occurrence(tup, lst):
    count = 0
    for item in tup:
        if item in lst:
            count += 1
    return count

# Test the function
assert count_Occurrence(('a', 'a', 'c', 'b', 'd'), ['a', 'b']) == 3