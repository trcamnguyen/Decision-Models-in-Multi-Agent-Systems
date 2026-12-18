def toggle_middle_bits(n):
    # Convert the number to binary and remove the '0b' prefix
    binary = bin(n)[2:]
    
    # Calculate the length of the binary representation
    length = len(binary)
    
    # If the length is less than 3, there are no middle bits to toggle
    if length < 3:
        return n
    
    # Create a new binary string with the middle bits toggled
    new_binary = binary[0] + ''.join('1' if bit == '0' else '0' for bit in binary[1:-1]) + binary[-1]
    
    # Convert the new binary string back to an integer
    return int(new_binary, 2)