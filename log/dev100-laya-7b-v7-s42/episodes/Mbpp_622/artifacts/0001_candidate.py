def get_median(arr1, arr2, n):
    i = 0
    j = 0
    m1 = -1
    m2 = -1
    
    count = 0
    while count < n + 1:
        count += 1
        m2 = m1
        if i == n:
            m1 = arr2[0]
            j += 1
        elif j == n:
            m1 = arr1[0]
            i += 1
        elif arr1[i] <= arr2[j]:
            m1 = arr1[i]
            i += 1
        else:
            m1 = arr2[j]
            j += 1
    
    return (m1 + m2) / 2.0