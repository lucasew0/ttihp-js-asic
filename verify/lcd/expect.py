"""What a person should read after a text, written from the description in words: lines of 16, a new line (or the 17th character) goes to
the other line, and what stood there is overwritten, blanks up to its end when the next line begins."""


def glass(text):
    lines, row, col = [[" "] * 16, [" "] * 16], 0, 0
    for c in text.replace("\r", ""):
        if c == "\n" or col == 16:
            lines[row][col:] = " " * (16 - col)
            row, col = 1 - row, 0
        if c != "\n":
            lines[row][col] = c
            col += 1
    return ["".join(x) for x in lines]
