def check(a, b, x, y):
    if not x:
        return -y
    return (a in b, a is not b)
