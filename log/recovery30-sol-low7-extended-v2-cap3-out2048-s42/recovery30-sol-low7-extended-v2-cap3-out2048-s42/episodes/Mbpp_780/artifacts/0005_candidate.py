def find_combinations(tuples):
    result = []
    n = len(tuples)
    for i in range(n):
        for j in range(i + 1, n):
            result.append((tuples[i][0] + tuples[j][0], tuples[i][1] + tuples[j][1]))
    return result