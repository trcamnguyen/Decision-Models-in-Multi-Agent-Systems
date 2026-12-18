def get_median(arr1, arr2, n):
    if n == 0:
        return 0
    if n == 1:
        return (arr1[0] + arr2[0]) / 2
    if n == 2:
        return (max(arr1[0], arr2[0]) + min(arr1[1], arr2[1])) / 2

    mid1 = arr1[n // 2]
    mid2 = arr2[n // 2]

    if mid1 == mid2:
        return mid1

    if mid1 < mid2:
        if n % 2 == 0:
            return (max(mid1, arr2[n // 2 - 1]) + min(mid2, arr1[n // 2])) / 2
        else:
            return max(mid1, arr2[n // 2 - 1])
    else:
        if n % 2 == 0:
            return (max(mid2, arr1[n // 2 - 1]) + min(mid1, arr2[n // 2])) / 2
        else:
            return max(mid2, arr1[n // 2 - 1])