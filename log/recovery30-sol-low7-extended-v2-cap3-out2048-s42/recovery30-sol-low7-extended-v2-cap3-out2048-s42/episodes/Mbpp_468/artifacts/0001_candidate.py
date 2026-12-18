def max_product(arr):
    n = len(arr)
    if n == 0:
        return 0
    if n == 1:
        return arr[0]
    
    max_product = [0] * n
    max_product[0] = arr[0]
    
    for i in range(1, n):
        max_product[i] = arr[i]
        for j in range(i):
            if arr[i] > arr[j] and max_product[i] < max_product[j] * arr[i]:
                max_product[i] = max_product[j] * arr[i]
    
    return max(max_product)