def capital_words_spaces(s):
    return ' '.join(word for word in s.split(' ') if word[0].isupper())

# Test the function
assert capital_words_spaces("Python") == 'Python'
assert capital_words_spaces("Python Is Fun") == 'Python Is Fun'