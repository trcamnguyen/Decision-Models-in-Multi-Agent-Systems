def max_product(arr):
    n = len(arr)
    if n == 0:
        return 0
    if n == 1:
        return arr[0]
    
    dp = [0] * n
    dp[0] = arr[0]
    max_product = arr[0]
    
    for i in range(1, n):
        dp[i] = arr[i]
        for j in range(i):
            if arr[i] % arr[j] == 0 and dp[i] < dp[j] * arr[i]:
                dp[i] = dp[j] * arr[i]
        max_product = max(max_product, dp[i])
    
    return max_product