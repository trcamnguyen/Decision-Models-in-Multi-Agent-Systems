def cal_sum(n):
    if n <= 0:
        return 0
    elif n == 1:
        return 2
    elif n == 2:
        return 5
    
    perrin = [3, 0, 2]
    for i in range(3, n):
        next_value = perrin[i-2] + perrin[i-3]
        perrin.append(next_value)
    
    return sum(perrin)