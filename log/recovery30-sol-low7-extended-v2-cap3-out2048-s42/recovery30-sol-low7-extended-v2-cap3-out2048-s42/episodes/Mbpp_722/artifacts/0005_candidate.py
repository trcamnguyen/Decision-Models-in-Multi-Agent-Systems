def filter_data(students, min_height, min_weight):
    filtered_students = {}
    for name, data in students.items():
        height, weight = data
        if isinstance(height, (int, float)) and isinstance(weight, (int, float)):
            if height > min_height and weight > min_weight:
                filtered_students[name] = data
    return filtered_students