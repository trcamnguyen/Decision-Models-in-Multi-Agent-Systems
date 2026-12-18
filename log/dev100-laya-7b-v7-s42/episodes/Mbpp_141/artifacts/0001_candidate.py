def pancake_sort(arr):
    def flip(sub_arr, k):
        sub_arr[:k+1] = reversed(sub_arr[:k+1])

    n = len(arr)
    for i in range(n, 1, -1):
        # Find the index of the maximum element in arr[0..i-1]
        max_index = arr.index(max(arr[:i]))
        
        # Move the maximum element to the beginning
        if max_index != i - 1:
            # Flip the array from 0 to max_index
            flip(arr, max_index)
            # Flip the array from 0 to i-1
            flip(arr, i - 1)
    
    return arr

# Test the function
assert pancake_sort([15, 79, 25, 38, 69]) == [15, 25, 38, 69, 79]