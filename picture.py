# The memory for the picture. Import this before anything else: it needs one
# unbroken block, and loading other code first may not leave one.
W, H = 320, 200
BUF = bytearray(W * H * 2)
