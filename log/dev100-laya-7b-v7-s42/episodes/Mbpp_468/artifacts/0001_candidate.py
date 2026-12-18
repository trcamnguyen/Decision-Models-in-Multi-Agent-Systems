def max_product(arr):
    n = len(arr)
    if n == 0:
        return 0
    if n == 1:
        return arr[0]
    
    # Initialize the dp array where dp[i] will store the maximum product
    # of an increasing subsequence ending with arr[i]
    dp = [0] * n
    for i in range(n):
        dp[i] = arr[i]
    
    # Fill dp array
    for i in range(1, n):
        for j in range(i):
            if arr[i] > arr[j] and dp[i] < dp[j] * arr[i]:
                dp[i] = dp[j] * arr[i]
    
    # The maximum value in dp array is the answer
    return max(dp)