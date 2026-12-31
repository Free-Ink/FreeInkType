"""Offline, per-size stem fitting against Pebble Gothic. No letter rules run on the watch."""

import unicodedata

import numpy as np

# The Latin drawings already have the correct small-size grid and bearings.
LINKS = dict(zip("АВЕКМНОРСТХаеорсухІіЈјЅѕЁёӀ", "ABEKMHOPCTXaeopcyxIiJjSsËëI", strict=True))
LETTERS = "АБВГДЕЁЖЗИЙКЛМНОПРСТУФХЦЧШЩЪЫЬЭЮЯІЇЄҐЎЈЅЏЊЉӘӨҮҰҺҢҚҒҖҶҲ"
MARKS = {0x300: "À", 0x301: "Á", 0x304: "Ā", 0x306: "Ă", 0x308: "Ä", 0x30B: "Ő"}


def resize(mask, h, w):
    iy = np.linspace(0, len(mask) - 1, h).round().astype(int)
    ix = np.linspace(0, mask.shape[1] - 1, w).round().astype(int)
    return mask[iy][:, ix].copy()


def ring(h, w, t, k, flat=False):
    # A rounded bowl with straight shoulders and a controlled white counter.
    a = np.ones((h, w), dtype="u1")
    radius = max(1, min(w, h) // 2)
    previous = 0
    for y in range((h + 1) // 2):
        dy = max(0, radius - y - 0.35)
        n = round(radius - (radius**2 - dy**2) ** 0.5)
        n = min((w - 1) // 2, max(n, 1 if y == 0 else 0))
        inner = max(previous, n + t)
        for j in (y, h - y - 1):
            if not flat:
                a[j, :n] = 0
            a[j, w - n :] = 0
            if y >= k:
                a[j, (t if flat else inner) : w - inner] = 0
        previous = n
    return a


def trim(item):
    x, y, advance, mask = item
    rows, cols = np.nonzero(mask)
    if not cols.size:
        return item
    left, top = int(cols.min()), int(rows.min())
    return x + left, y + top, advance, mask[top : rows.max() + 1, left : cols.max() + 1]


class Grid:
    def __init__(self, stock):
        self.stock = {k: trim(v) for k, v in stock.items()}
        H = self.mask("H")
        self.cap = len(H)
        self.low = len(self.mask("n"))
        self.t = int(H[0].sum()) // 2
        self.tail = len(self.mask("p")) - self.low

    def mask(self, c):
        return self.stock[c][3]

    def fit(self, c):
        if c in LINKS:
            x, y, a, mask = self.stock[LINKS[c]]
            mask = mask.copy()
            if c == "а" and (self.t >= 4 or (self.t == 2 and len(mask) == 8)):
                # Keep an open aperture at the top of the double-storey a.
                mid = len(mask) // 2
                mask[mid - self.t : mid, : self.t] = 0
            elif c == "ѕ" and (self.t >= 4 or (self.t == 2 and len(mask) == 8)):
                mask[self.t : self.t + self.t // 2, -self.t :] = 0
                mask[-(self.t + self.t // 2) : -self.t, : self.t] = 0
        else:
            x, _, a, reference = self.stock["H" if c.isupper() else "n"]
            gap = a - reference.shape[1]
            mask, y = self.draw(c, *reference.shape)
            x, y, a, mask = trim((x, y, mask.shape[1] + gap, mask))
        # A text run can switch scripts on either side of an overhanging letter.
        x = max(x, 0)
        a = max(a, mask.shape[1] + x + 1)
        return x, y, a, mask

    def draw(self, c, h, w):
        upper = c.upper()
        cap = c.isupper()
        t = self.t
        k = min(t, (h - 2) // 3)
        middle = (h - k) // 2
        y = -h

        def blank(width=w):
            return np.zeros((h, width), dtype="u1")

        def bar(a, top, thick=k):
            a[top : top + thick] = 1

        if upper in "ҢҚҖҶҲ":
            base = dict(zip("ҢҚҖҶҲ", "НКЖЧХ", strict=True))[upper]
            letter = base if cap else base.lower()
            m = self.stock[LINKS[letter]][3] if letter in LINKS else self.draw(letter, h, w)[0]
            tail = max(2, self.tail // 2)
            dx = max(1, t // 2)
            b = np.pad(m, ((0, tail), (0, dx)))
            b[h - t : h, -dx - t :] = 1
            b[h:, -t:] = 1
        elif upper in "ЊЉ":
            stem = "Н" if upper == "Њ" else "Л"
            left = self.draw(stem, h, w)[0]
            right = self.draw("Ь", h, w)[0]
            b = np.hstack([left, right[:, t:]])
        elif upper == "Џ":
            b = blank(w + (w - t) % 2)
            b[:, :t] = b[:, -t:] = 1
            b[-t:] = 1
            p = (b.shape[1] - t) // 2
            b = np.pad(b, ((0, max(2, self.tail // 2)), (0, 0)))
            b[h:, p : p + t] = 1
        elif upper in "ӘӨ":
            b = self.mask("O" if cap else "o").copy()
            if c == "ә":
                b = self.mask("e")[::-1, ::-1]
            else:
                if c == "Ә":
                    b[max(t, h // 4) : middle, : t + 1] = 0
                bar(b, middle, k)
        elif upper in "ҮҰ":
            if cap:
                b = self.mask("Y").copy()
            else:
                b = self.mask("v").copy()
                p = (b.shape[1] - t) // 2
                b = np.pad(b, ((0, self.tail), (0, 0)))
                b[h - 1 :, p : p + t] = 1
            if upper == "Ұ":
                p = (b.shape[1] - t) // 2
                b[h - 1 - k : h - 1, p - t : p + 2 * t] = 1
        elif upper == "Һ":
            b = self.mask("h" if cap else "n").copy()
            if not cap:
                b = np.pad(b, ((0, self.tail), (0, 0)))
                b[h:, -t:] = 1
        elif upper in "НПГҐҒТШЩЦ":
            if upper in "ГҐҒ":
                b = blank(max(t + 2, w - 1))
                b[:, :t] = 1
                bar(b, 0, t)
                if upper == "Ґ":
                    b = np.pad(b, ((t, 0), (0, 0)))
                    b[:t, -t:] = 1
                    y -= t
                if upper == "Ғ":
                    b = np.pad(b, ((0, 0), (t, 0)))
                    b[middle : middle + k, :-1] = 1
            elif upper == "Т":
                b = blank(w + (w - t) % 2)
                p = (b.shape[1] - t) // 2
                b[:, p : p + t] = 1
                bar(b, 0, t)
            else:
                n = 3 if upper in "ШЩ" else 2
                step = w - t if n == 2 else max(t + 1, (self.mask("m").shape[1] - t + 1) // 2)
                b = blank(step * (n - 1) + t)
                for p in range(0, step * n, step):
                    b[:, p : p + t] = 1
                bar(b, 0 if upper == "П" else (h - t) // 2 if upper == "Н" else h - t, t)
                if upper in "ЩЦ":
                    extra = max(1, t // 2)
                    b = np.pad(b, ((0, max(2, self.tail // 2)), (0, extra)))
                    b[h - t :, -t:] = 1
        elif upper in "ИЙ":
            if cap:
                b = self.mask("N")[:, ::-1]
            else:
                b = blank()
                b[:, :t] = b[:, -t:] = 1
                for j, p in enumerate(np.linspace(w - t, 0, h).round().astype(int)):
                    b[j, p : p + t] = 1
            if upper == "Й":
                breve = self.mask("Ğ" if cap else "ă")[:-h]
                b = np.vstack((resize(breve, len(breve), b.shape[1]), b))
                y = -len(b)
        elif upper in "ДЛ":
            b = blank(w + t + 1)
            b[:, -t:] = 1
            b[:t, t + 1 :] = 1
            for j, p in enumerate(np.linspace(t + 1, t, h - t).round().astype(int)):
                b[j, p : p + t] = 1
            b[-t:, : 2 * t] = 1
            if upper == "Д":
                b[-t:] = 1
                b = np.pad(b, ((0, max(2, self.tail // 2)), (0, 1)))
                b[h - t :, :t] = b[h - t :, -t:] = 1
        elif c in "Бв" or upper in "ЬЫЪ":
            # Use the same lower counter for hard and soft signs, with no extra ink.
            b = blank(max(w, 2 * t + 2))
            b[middle:] = ring(h - middle, b.shape[1], t, k, flat=True)
            if c == "в":
                b[: middle + k] |= ring(middle + k, b.shape[1], t, k, flat=True)
                b[middle : middle + k, -max(1, t // 2) :] = 0
            if c == "Б":
                bar(b, 0, t)
            b[:, :t] = 1
            if upper == "Ы":
                b = np.pad(b, ((0, 0), (0, t + max(t, 2))))
                b[:, -t:] = 1
            if upper == "Ъ":
                b = np.pad(b, ((0, 0), (max(2, t), 0)))
                b[:t, : max(2, t)] = 1
        elif c == "б":
            b = np.pad(self.mask("o"), ((self.cap - h, 0), (0, 0)))
            turn = self.cap - h
            b[:t, 1:] = 1
            b[1 : turn + h // 2, :t] = 1
            y = -len(b)
        elif upper == "Я":
            if cap:
                b = self.mask("R")[:, ::-1]
            else:
                b = blank(max(w, 2 * t + 2))
                b[: middle + k] = ring(middle + k, b.shape[1], t, k, flat=True)[:, ::-1]
                b[:, -t:] = 1
                for j, p in enumerate(
                    np.linspace(max(t, w // 2), 0, h - middle - k).round().astype(int)
                ):
                    b[middle + k + j, p : p + t] = 1
        elif upper == "Ч":
            b = blank()
            arc = ring(h, w, t, t)
            b[: middle + t] = arc[-(middle + t) :, :w]
            b[: h // 2, :t] = 1
            b[middle : middle + t, w // 2 :] = 1
            b[:, -t:] = 1
        elif c == "к" or upper == "Ж":
            b = self.mask("K" if cap else "k")[-h:].copy()
            if upper == "Ж":
                b = np.hstack((b[:, t:][:, ::-1], b))
        elif upper in "ЭЄ":
            b = self.mask("C" if cap else "c").copy()
            b[middle - 1 : middle + k + 1, t:] = 0
            b[middle : middle + k, : max(t + 1, b.shape[1] - max(t, 2))] = 1
            if upper == "Э":
                b = b[:, ::-1]
        elif upper == "Ю":
            b = np.pad(self.mask("O" if cap else "o"), ((0, 0), (t + max(2, t), 0)))
            b[:, :t] = 1
            b[middle : middle + k, : t + max(2, t)] = 1
        elif upper == "Ф":
            pad = max(t, self.tail // 2)
            thick = max(1, t)
            width = 3 * thick + 2 * max(1, (w - thick) // 2)
            b = ring(h - 2 * pad if cap else h, width, t, k)
            b = np.pad(b, ((pad, pad) if cap else (self.cap - h, self.tail), (0, 0)))
            p = (width - t) // 2
            b[:, p : p + t] = 1
            if not cap:
                y = -self.cap
        elif c == "м":
            # A diagonal stepped on the final grid never loses a row.
            b = blank(2 * (w - t) + t)
            b[:, :t] = b[:, -t:] = 1
            for j, p in enumerate(np.linspace(0, w - t, h - max(1, t)).round().astype(int)):
                b[j, p : p + t] = 1
                b[j, b.shape[1] - p - t : b.shape[1] - p] = 1
        elif upper == "З":
            b = resize(self.mask("3"), h, w)
            b[middle - 1, : w // 2] = 0
        elif c in "УЎў":
            b = self.mask("y").copy()
            if cap:
                b = blank(w + t)
                turn = h - t
                for j, p in enumerate(np.linspace(w, t, turn).round().astype(int)):
                    b[j, p : p + t] = 1
                    q = round((w + t) * j / h)
                    if q <= p:
                        b[j, q : q + t] = 1
                b[-t:, : 2 * t] = 1
            if upper == "Ў":
                breve = self.mask("Ğ" if cap else "ă")[:-h]
                b = np.vstack((resize(breve, len(breve), b.shape[1]), b))
                y -= len(breve)
        elif upper == "Ї":
            gap = max(t, 2)
            b = np.zeros((h + 1 + t, 2 * t + gap), dtype="u1")
            b[:t, :t] = b[:t, -t:] = 1
            p = (b.shape[1] - t) // 2
            b[-h:, p : p + t] = 1
            y = -len(b)
        else:
            raise ValueError(c)
        return b, y


def fitted(stock):
    grid = Grid(stock)
    table = {c: grid.fit(c) for c in LETTERS + LETTERS.lower()}
    for cp in range(0x400, 0x530):
        c = chr(cp)
        parts = unicodedata.normalize("NFD", c)
        if c in table or len(parts) != 2 or parts[0] not in table or ord(parts[1]) not in MARKS:
            continue
        x, y, a, body = table[parts[0]]
        accent = MARKS[ord(parts[1])]
        label = accent if c.isupper() else accent.lower()
        height = grid.cap if c.isupper() else grid.low
        mark = grid.mask(label)[:-height]
        if not len(mark):
            continue
        width = body.shape[1]
        if ord(parts[1]) in (0x300, 0x301, 0x30B):
            # Never resample a one-pixel diagonal into disconnected dots.
            double = ord(parts[1]) == 0x30B
            t = max(1, (grid.t + 1) // 2)
            rise = max(2, len(mark) - 1)
            run = min(rise - 1, max(1, (width - 1) // 2 - t if double else width // 2))
            stroke = np.zeros((rise + 1, t + run), dtype="u1")
            for j, p in enumerate(np.linspace(run, 0, rise).round().astype(int)):
                stroke[j, p : p + t] = 1
            if double:
                mark = np.hstack([stroke, np.zeros((rise + 1, 1), "u1"), stroke])
            else:
                mark = stroke[:, ::-1] if ord(parts[1]) == 0x300 else stroke
            if mark.shape[1] > width:
                extra = mark.shape[1] - width
                body = np.pad(body, ((0, 0), (extra // 2, extra - extra // 2)))
                width += extra
                a += extra
        if mark.shape[1] > width:
            mark = resize(mark, len(mark), width)
        dx = (width - mark.shape[1]) // 2
        mark = np.pad(mark, ((0, 0), (dx, width - mark.shape[1] - dx)))
        table[c] = trim((x, y - len(mark), a, np.vstack([mark, body])))
    return table
