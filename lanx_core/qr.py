"""Minimal, dependency-free QR code generator (byte mode, ECC level L).

Supports versions 1-15 (up to 520 UTF-8 bytes), which easily covers LanX
pairing URLs. Returns an SVG string that can be dropped straight into a web
page or served via HTTP.
"""

from functools import lru_cache

EXP = [0] * 512
LOG = [0] * 256
_x = 1
for _i in range(255):
    EXP[_i] = _x
    LOG[_x] = _i
    _x <<= 1
    if _x & 0x100:
        _x ^= 0x11D
for _i in range(255, 512):
    EXP[_i] = EXP[_i - 255]

# (data_codewords, ec_per_block, g1_blocks, g1_len, g2_blocks, g2_len)
# for QR versions 1-15 at ECC level L.
_SPECS = {
    1:  (19,  7, 1, 19, 0, 0),
    2:  (34, 10, 1, 34, 0, 0),
    3:  (55, 15, 1, 55, 0, 0),
    4:  (80, 20, 1, 80, 0, 0),
    5:  (108, 26, 1, 108, 0, 0),
    6:  (136, 18, 2, 68, 0, 0),
    7:  (156, 20, 2, 78, 0, 0),
    8:  (194, 24, 2, 97, 0, 0),
    9:  (232, 30, 2, 116, 0, 0),
    10: (274, 18, 2, 68, 2, 69),
    11: (324, 20, 4, 81, 0, 0),
    12: (370, 24, 2, 92, 2, 93),
    13: (428, 26, 4, 107, 0, 0),
    14: (461, 30, 3, 115, 1, 116),
    15: (523, 22, 5, 87, 1, 88),
}

_ALIGN = {
    1: [],
    2: [6, 18],
    3: [6, 22],
    4: [6, 26],
    5: [6, 30],
    6: [6, 34],
    7: [6, 22, 38],
    8: [6, 24, 42],
    9: [6, 26, 46],
    10: [6, 28, 50],
    11: [6, 30, 54],
    12: [6, 32, 58],
    13: [6, 34, 62],
    14: [6, 26, 46, 66],
    15: [6, 26, 48, 70],
}


def _mul(a, b):
    if a == 0 or b == 0:
        return 0
    return EXP[LOG[a] + LOG[b]]


@lru_cache(maxsize=32)
def _generator(degree):
    poly = [1]
    for i in range(degree):
        nxt = [0] * (len(poly) + 1)
        for j, value in enumerate(poly):
            nxt[j] ^= value
            nxt[j + 1] ^= _mul(value, EXP[i])
        poly = nxt
    return tuple(poly)


def _ecc(data, degree):
    gen = _generator(degree)
    result = [0] * degree
    for byte in data:
        factor = byte ^ result[0]
        result.pop(0)
        result.append(0)
        for i in range(degree):
            result[i] ^= _mul(gen[i + 1], factor)
    return result


def _data_codewords(payload, data_len, version):
    bits = []

    def put(value, length):
        for i in range(length - 1, -1, -1):
            bits.append((value >> i) & 1)

    put(4, 4)                                  # byte mode
    put(len(payload), 8 if version < 10 else 16)
    for byte in payload:
        put(byte, 8)
    capacity = data_len * 8
    put(0, min(4, capacity - len(bits)))
    while len(bits) % 8:
        bits.append(0)
    codewords = [int("".join(map(str, bits[i:i + 8])), 2)
                 for i in range(0, len(bits), 8)]
    pad = 0xEC
    while len(codewords) < data_len:
        codewords.append(pad)
        pad = 0x11 if pad == 0xEC else 0xEC
    return codewords


def _encode_blocks(codewords, spec):
    _, ec_len, g1_n, g1_len, g2_n, g2_len = spec
    blocks = []
    pos = 0
    for _ in range(g1_n):
        blocks.append(codewords[pos:pos + g1_len])
        pos += g1_len
    for _ in range(g2_n):
        blocks.append(codewords[pos:pos + g2_len])
        pos += g2_len
    ec_blocks = [_ecc(block, ec_len) for block in blocks]

    interleaved = []
    max_data = max(len(block) for block in blocks)
    for i in range(max_data):
        for block in blocks:
            if i < len(block):
                interleaved.append(block[i])
    for i in range(ec_len):
        for ec in ec_blocks:
            interleaved.append(ec[i])
    return interleaved


def _mask(bit, row, col, pattern):
    if pattern == 0:
        return bit ^ ((row + col) % 2 == 0)
    if pattern == 1:
        return bit ^ (row % 2 == 0)
    if pattern == 2:
        return bit ^ (col % 3 == 0)
    if pattern == 3:
        return bit ^ ((row + col) % 3 == 0)
    if pattern == 4:
        return bit ^ ((row // 2 + col // 3) % 2 == 0)
    if pattern == 5:
        return bit ^ ((row * col) % 2 + (row * col) % 3 == 0)
    if pattern == 6:
        return bit ^ (((row * col) % 2 + (row * col) % 3) % 2 == 0)
    return bit ^ (((row + col) % 2 + (row * col) % 3) % 2 == 0)


def _penalty(matrix, size):
    score = 0
    for row in range(size):
        run = 1
        for col in range(1, size):
            if matrix[row][col] == matrix[row][col - 1]:
                run += 1
                if run == 5:
                    score += 3
                elif run > 5:
                    score += 1
            else:
                run = 1
    for col in range(size):
        run = 1
        for row in range(1, size):
            if matrix[row][col] == matrix[row - 1][col]:
                run += 1
                if run == 5:
                    score += 3
                elif run > 5:
                    score += 1
            else:
                run = 1
    for row in range(size - 1):
        for col in range(size - 1):
            if (matrix[row][col] == matrix[row][col + 1] ==
                    matrix[row + 1][col] == matrix[row + 1][col + 1]):
                score += 3
    dark = sum(sum(row) for row in matrix)
    score += int(abs(dark * 100 / (size * size) - 50) / 5) * 10
    return score


def _format_bits(mask):
    data = (1 << 3) | mask          # ECC level L = 01
    rem = data << 10
    for i in range(14, 9, -1):
        if rem & (1 << i):
            rem ^= 0x537 << (i - 10)
    return ((data << 10) | rem) ^ 0x5412


def _version_bits(version):
    rem = version << 12
    for i in range(17, 11, -1):
        if rem & (1 << i):
            rem ^= 0x1F25 << (i - 12)
    return (version << 12) | rem


def qr_matrix(text):
    """Return (size, matrix) where matrix is a grid of 0/1 integers."""
    payload = text.encode("utf-8")
    version = None
    for candidate in sorted(_SPECS):
        overhead = 2 if candidate < 10 else 3
        if len(payload) + overhead <= _SPECS[candidate][0]:
            version = candidate
            break
    if version is None:
        raise ValueError("text too long for QR version 15")

    spec = _SPECS[version]
    codewords = _data_codewords(payload, spec[0], version)
    all_words = _encode_blocks(codewords, spec)
    data_bits = []
    for word in all_words:
        for i in range(7, -1, -1):
            data_bits.append((word >> i) & 1)

    size = 17 + 4 * version
    matrix = [[0] * size for _ in range(size)]
    function = [[False] * size for _ in range(size)]

    def set_func(row, col, value):
        if 0 <= row < size and 0 <= col < size:
            matrix[row][col] = value
            function[row][col] = True

    # finder patterns and separators
    for row_off, col_off in ((0, 0), (0, size - 7), (size - 7, 0)):
        for r in range(-1, 8):
            for c in range(-1, 8):
                row, col = row_off + r, col_off + c
                inside = 0 <= r <= 6 and 0 <= c <= 6
                dark = inside and (r in (0, 6) or c in (0, 6) or
                                   (2 <= r <= 4 and 2 <= c <= 4))
                set_func(row, col, 1 if dark else 0)

    # timing patterns
    for i in range(size):
        if not function[6][i]:
            set_func(6, i, 1 if i % 2 == 0 else 0)
        if not function[i][6]:
            set_func(i, 6, 1 if i % 2 == 0 else 0)

    # alignment patterns (versions 2+)
    coords = _ALIGN[version]
    for center_r in coords:
        for center_c in coords:
            if ((center_r <= 8 and center_c <= 8) or
                    (center_r <= 8 and center_c >= size - 8) or
                    (center_r >= size - 8 and center_c <= 8)):
                continue
            for r in range(-2, 3):
                for c in range(-2, 3):
                    dark = max(abs(r), abs(c)) != 1
                    set_func(center_r + r, center_c + c, 1 if dark else 0)

    # dark module and reserved format areas (preserve timing modules at row/col 6)
    set_func(size - 8, 8, 1)
    for i in range(9):
        if not function[8][i]:
            set_func(8, i, 0)
        if not function[i][8]:
            set_func(i, 8, 0)
    for i in range(size - 8, size):
        set_func(8, i, 0)
        set_func(i, 8, 0)

    # version information areas (versions 7+)
    if version >= 7:
        vbits = _version_bits(version)
        for i in range(6):
            for j in range(3):
                bit = (vbits >> (i * 3 + j)) & 1
                set_func(i, size - 11 + j, bit)
                set_func(size - 11 + j, i, bit)

    # place data bits in the usual zig-zag order
    index = 0
    col = size - 1
    upward = True
    while col > 0:
        if col == 6:
            col -= 1
        rows = range(size - 1, -1, -1) if upward else range(size)
        for row in rows:
            for c in (col, col - 1):
                if not function[row][c]:
                    matrix[row][c] = data_bits[index] if index < len(data_bits) else 0
                    index += 1
        upward = not upward
        col -= 2

    # choose the mask with the lowest penalty
    best_mask, best_score = 0, None
    for mask in range(8):
        candidate = [[(_mask(matrix[r][c], r, c, mask) if not function[r][c]
                       else matrix[r][c]) for c in range(size)]
                     for r in range(size)]
        score = _penalty(candidate, size)
        if best_score is None or score < best_score:
            best_score, best_mask = score, mask

    for row in range(size):
        for col in range(size):
            if not function[row][col]:
                matrix[row][col] = _mask(matrix[row][col], row, col, best_mask)

    # format information (MSB bit 14 -> LSB bit 0)
    bits = _format_bits(best_mask)
    for i in range(6):
        matrix[8][i] = (bits >> (14 - i)) & 1
    matrix[8][7] = (bits >> 8) & 1
    matrix[8][8] = (bits >> 7) & 1
    matrix[7][8] = (bits >> 6) & 1
    for i in range(6):
        matrix[5 - i][8] = (bits >> (5 - i)) & 1
    for i in range(7):
        matrix[size - 1 - i][8] = (bits >> (14 - i)) & 1
    for i in range(8):
        matrix[8][size - 8 + i] = (bits >> (7 - i)) & 1
    matrix[size - 8][8] = 1

    return size, matrix


def qr_svg(text, scale=6, border=4):
    """Return an SVG image string for *text*."""
    size, matrix = qr_matrix(text)
    dimension = size + 2 * border
    paths = []
    for row in range(size):
        col = 0
        while col < size:
            if matrix[row][col]:
                start = col
                while col < size and matrix[row][col]:
                    col += 1
                paths.append("M%d,%dh%dv1h-%dz" % (start + border, row + border, col - start, col - start))
            else:
                col += 1
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 %d %d" '
        'shape-rendering="crispEdges" width="%d" height="%d">'
        '<rect width="100%%" height="100%%" fill="#fff"/>'
        '<path fill="#000" d="%s"/></svg>'
        % (dimension, dimension, dimension * scale, dimension * scale, "".join(paths))
    )
