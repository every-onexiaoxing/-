#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import zlib, struct, math, os, sys, json, itertools

# ================================================================ PNG
def png_read(path):
    d = open(path, "rb").read()
    if d[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("not png")
    pos, idat, plte = 8, b"", None
    w = h = bd = ct = None
    while pos < len(d):
        ln = struct.unpack(">I", d[pos:pos + 4])[0]
        typ = d[pos + 4:pos + 8]
        data = d[pos + 8:pos + 8 + ln]
        pos += 12 + ln
        if typ == b"IHDR":
            w, h, bd, ct, comp, filt, inter = struct.unpack(">IIBBBBB", data)
            if inter:
                raise ValueError("interlaced png unsupported")
        elif typ == b"PLTE":
            plte = data
        elif typ == b"IDAT":
            idat += data
        elif typ == b"IEND":
            break
    if bd != 8:
        raise ValueError("bit depth %s unsupported" % bd)
    raw = zlib.decompress(idat)
    bpp = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}[ct]
    stride = w * bpp
    out = bytearray(h * stride)
    prev = bytearray(stride)
    p = 0
    for y in range(h):
        f = raw[p]; p += 1
        line = bytearray(raw[p:p + stride]); p += stride
        if f == 1:
            for i in range(bpp, stride):
                line[i] = (line[i] + line[i - bpp]) & 255
        elif f == 2:
            for i in range(stride):
                line[i] = (line[i] + prev[i]) & 255
        elif f == 3:
            for i in range(stride):
                a = line[i - bpp] if i >= bpp else 0
                line[i] = (line[i] + ((a + prev[i]) >> 1)) & 255
        elif f == 4:
            for i in range(stride):
                a = line[i - bpp] if i >= bpp else 0
                b = prev[i]
                c = prev[i - bpp] if i >= bpp else 0
                pp = a + b - c
                pa, pb, pc = abs(pp - a), abs(pp - b), abs(pp - c)
                pr = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                line[i] = (line[i] + pr) & 255
        out[y * stride:(y + 1) * stride] = line
        prev = line

    pix = []
    for y in range(h):
        row = []
        base = y * stride
        for x in range(w):
            o = base + x * bpp
            if ct in (2, 6):
                row.append((out[o], out[o + 1], out[o + 2]))
            elif ct in (0, 4):
                v = out[o]; row.append((v, v, v))
            else:
                i = out[o] * 3
                row.append((plte[i], plte[i + 1], plte[i + 2]))
        pix.append(row)
    return w, h, pix


def sat_map(pix):
    m = []
    for row in pix:
        r = []
        for (R, G, B) in row:
            mx = max(R, G, B); mn = min(R, G, B)
            r.append(0 if mx == 0 else (mx - mn) * 255 // mx)
        m.append(r)
    return m


def gray_map(pix):
    return [[(r * 299 + g * 587 + b * 114) // 1000 for (r, g, b) in row] for row in pix]


def components(mask, w, h):
    seen = [[False] * w for _ in range(h)]
    comps = []
    for y in range(h):
        for x in range(w):
            if not mask[y][x] or seen[y][x]:
                continue
            stack = [(x, y)]
            seen[y][x] = True
            pts = []
            while stack:
                cx, cy = stack.pop()
                pts.append((cx, cy))
                for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1),
                               (1, 1), (1, -1), (-1, 1), (-1, -1)):
                    nx, ny = cx + dx, cy + dy
                    if 0 <= nx < w and 0 <= ny < h and mask[ny][nx] and not seen[ny][nx]:
                        seen[ny][nx] = True
                        stack.append((nx, ny))
            xs = [p[0] for p in pts]; ys = [p[1] for p in pts]
            comps.append({"x0": min(xs), "y0": min(ys),
                          "x1": max(xs) + 1, "y1": max(ys) + 1,
                          "area": len(pts), "pts": pts})
    return comps


def otsu(vals):
    hist = [0] * 256
    for v in vals:
        hist[max(0, min(255, int(v)))] += 1
    total = len(vals)
    if total == 0:
        return 128
    sum_all = sum(i * hist[i] for i in range(256))
    sumB = wB = 0
    best, thr = -1, 128
    for t in range(256):
        wB += hist[t]
        if wB == 0:
            continue
        wF = total - wB
        if wF == 0:
            break
        sumB += t * hist[t]
        mB = sumB / wB
        mF = (sum_all - sumB) / wF
        var = wB * wF * (mB - mF) ** 2
        if var > best:
            best, thr = var, t
    return thr


# ================================================================ TrueType
class TTF:
    def __init__(self, path):
        self.d = open(path, "rb").read()
        d = self.d
        if d[:4] == b"ttcf":
            off = struct.unpack(">I", d[12:16])[0]
            base = off
        else:
            base = 0
        self.base = base
        num = struct.unpack(">H", d[base + 4:base + 6])[0]
        self.tab = {}
        for i in range(num):
            o = base + 12 + 16 * i
            tag = d[o:o + 4].decode("latin1")
            off, ln = struct.unpack(">II", d[o + 8:o + 16])
            self.tab[tag] = (off, ln)
        head = self.tab["head"][0]
        self.upem = struct.unpack(">H", d[head + 18:head + 20])[0]
        self.iloc = struct.unpack(">h", d[head + 50:head + 52])[0]
        maxp = self.tab["maxp"][0]
        self.ng = struct.unpack(">H", d[maxp + 4:maxp + 6])[0]
        self.loca = self._loca()
        self.cmap = self._cmap()

    def _loca(self):
        off, ln = self.tab["loca"]
        d = self.d
        if self.iloc == 0:
            return [struct.unpack(">H", d[off + 2 * i:off + 2 * i + 2])[0] * 2
                    for i in range(self.ng + 1)]
        return [struct.unpack(">I", d[off + 4 * i:off + 4 * i + 4])[0]
                for i in range(self.ng + 1)]

    def _cmap(self):
        off, ln = self.tab["cmap"]
        d = self.d
        n = struct.unpack(">H", d[off + 2:off + 4])[0]
        best = None
        for i in range(n):
            pid, eid, sub = struct.unpack(">HHI", d[off + 4 + 8 * i:off + 12 + 8 * i])
            fmt = struct.unpack(">H", d[off + sub:off + sub + 2])[0]
            if fmt == 4 and (pid, eid) in ((3, 1), (3, 10), (0, 3), (0, 4)):
                best = off + sub
                if (pid, eid) == (3, 1):
                    break
        if best is None:
            return None
        p = best
        segX2 = struct.unpack(">H", d[p + 6:p + 8])[0]
        seg = segX2 // 2
        end = [struct.unpack(">H", d[p + 14 + 2 * i:p + 16 + 2 * i])[0] for i in range(seg)]
        start_o = p + 16 + segX2
        start = [struct.unpack(">H", d[start_o + 2 * i:start_o + 2 + 2 * i])[0] for i in range(seg)]
        delta_o = start_o + segX2
        delta = [struct.unpack(">h", d[delta_o + 2 * i:delta_o + 2 + 2 * i])[0] for i in range(seg)]
        range_o = delta_o + segX2
        roff = [struct.unpack(">H", d[range_o + 2 * i:range_o + 2 + 2 * i])[0] for i in range(seg)]

        def lookup(ch):
            c = ord(ch)
            for i in range(seg):
                if start[i] <= c <= end[i]:
                    if roff[i] == 0:
                        return (c + delta[i]) & 0xFFFF
                    addr = range_o + 2 * i + roff[i] + 2 * (c - start[i])
                    g = struct.unpack(">H", d[addr:addr + 2])[0]
                    return 0 if g == 0 else (g + delta[i]) & 0xFFFF
            return 0
        return lookup

    def contours(self, ch):
        gid = self.cmap(ch) if self.cmap else 0
        if not gid or gid >= len(self.loca) - 1:
            return []
        o = self.tab["glyf"][0] + self.loca[gid]
        end = self.tab["glyf"][0] + self.loca[gid + 1]
        if end <= o:
            return []
        d = self.d
        nc = struct.unpack(">h", d[o:o + 2])[0]
        if nc < 0:
            return []
        p = o + 10
        ends = [struct.unpack(">H", d[p + 2 * i:p + 2 + 2 * i])[0] for i in range(nc)]
        p += 2 * nc
        ilen = struct.unpack(">H", d[p:p + 2])[0]
        p += 2 + ilen
        npts = (ends[-1] + 1) if ends else 0
        flags = []
        while len(flags) < npts:
            f = d[p]; p += 1
            flags.append(f)
            if f & 8:
                rep = d[p]; p += 1
                flags.extend([f] * rep)
        xs, v = [], 0
        for f in flags:
            if f & 2:
                dx = d[p]; p += 1
                v += dx if (f & 16) else -dx
            elif not (f & 16):
                v += struct.unpack(">h", d[p:p + 2])[0]; p += 2
            xs.append(v)
        ys, v = [], 0
        for f in flags:
            if f & 4:
                dy = d[p]; p += 1
                v += dy if (f & 32) else -dy
            elif not (f & 32):
                v += struct.unpack(">h", d[p:p + 2])[0]; p += 2
            ys.append(v)
        out, s = [], 0
        for e in ends:
            pts = [(xs[i], ys[i], bool(flags[i] & 1)) for i in range(s, e + 1)]
            s = e + 1
            if pts:
                out.append(pts)
        return out

    def raster(self, ch, size, angle=0.0):

        cs = self.contours(ch)
        if not cs:
            return None
        sc = size / float(self.upem)
        SS = 3
        polys = []
        for pts in cs:
            n = len(pts)
            if n < 2:
                continue

            on_idx = [i for i in range(n) if pts[i][2]]
            if on_idx:
                si = on_idx[0]
                start = (pts[si][0], pts[si][1])
            else:
                si = 0
                start = ((pts[0][0] + pts[1 % n][0]) / 2.0,
                         (pts[0][1] + pts[1 % n][1]) / 2.0)
            poly = [start]
            cur = start
            i = (si + 1) % n
            guard = 0
            while guard < n * 2 + 4:
                guard += 1
                x, y, on = pts[i]
                if on:
                    poly.append((x, y)); cur = (x, y); i = (i + 1) % n
                else:
                    nx, ny, non = pts[(i + 1) % n]
                    if non:

                        for k in range(1, 5):
                            t = k / 4.0
                            bx = (1 - t) ** 2 * cur[0] + 2 * (1 - t) * t * x + t * t * nx
                            by = (1 - t) ** 2 * cur[1] + 2 * (1 - t) * t * y + t * t * ny
                            poly.append((bx, by))
                        cur = (nx, ny); i = (i + 2) % n
                    else:
                        mx, my = (x + nx) / 2.0, (y + ny) / 2.0
                        for k in range(1, 4):
                            t = k / 3.0
                            bx = (1 - t) ** 2 * cur[0] + 2 * (1 - t) * t * x + t * t * mx
                            by = (1 - t) ** 2 * cur[1] + 2 * (1 - t) * t * y + t * t * my
                            poly.append((bx, by))
                        cur = (mx, my); i = (i + 1) % n
                if i == (si + 1) % n and len(poly) > 2:
                    break
            polys.append([(px * sc, -py * sc) for (px, py) in poly])
        if not polys:
            return None
        xs = [p[0] for poly in polys for p in poly]
        ys = [p[1] for poly in polys for p in poly]
        x0, x1 = min(xs), max(xs)
        y0, y1 = min(ys), max(ys)
        W = max(2, int(math.ceil(x1 - x0)) + 2)
        H = max(2, int(math.ceil(y1 - y0)) + 2)
        Ws, Hs = W * SS, H * SS
        acc = [[0] * Ws for _ in range(Hs)]

        edges = []
        for poly in polys:
            pts2 = [((p[0] - x0 + 1) * SS, (p[1] - y0 + 1) * SS) for p in poly]
            m = len(pts2)
            for k in range(m):
                ax, ay = pts2[k]
                bx, by = pts2[(k + 1) % m]
                if ay != by:
                    edges.append((ax, ay, bx, by))
        for yy in range(Hs):
            yc = yy + 0.5
            xc = []
            for (ax, ay, bx, by) in edges:
                if (ay <= yc < by) or (by <= yc < ay):
                    t = (yc - ay) / (by - ay)
                    xc.append(ax + t * (bx - ax))
            if len(xc) < 2:
                continue
            xc.sort()
            for k in range(0, len(xc) - 1, 2):
                a = max(0, int(round(xc[k])))
                b = min(Ws - 1, int(round(xc[k + 1])) - 1)
                for xx in range(a, b + 1):
                    acc[yy][xx] = 1
        mask = [[0] * W for _ in range(H)]
        for y in range(H):
            for x in range(W):
                tot = 0
                for dy in range(SS):
                    row = acc[y * SS + dy]
                    for dx in range(SS):
                        tot += row[x * SS + dx]
                mask[y][x] = 1 if tot * 2 >= SS * SS else 0
        if angle:
            mask = rotate(mask, angle)
        return crop(mask)


def crop(m):
    ys = [y for y in range(len(m)) if any(m[y])]
    if not ys:
        return None
    xs = [x for x in range(len(m[0])) if any(m[y][x] for y in ys)]
    return [row[min(xs):max(xs) + 1] for row in m[min(ys):max(ys) + 1]]


def rotate(m, ang):
    h, w = len(m), len(m[0])
    cx, cy = (w - 1) / 2.0, (h - 1) / 2.0
    a = math.radians(ang)
    ca, sa = math.cos(a), math.sin(a)
    out = [[0] * w for _ in range(h)]
    for y in range(h):
        for x in range(w):
            if not m[y][x]:
                continue
            dx, dy = x - cx, y - cy
            nx = int(round(cx + dx * ca - dy * sa))
            ny = int(round(cy + dx * sa + dy * ca))
            if 0 <= nx < w and 0 <= ny < h:
                out[ny][nx] = 1
    return out


def norm32(m, n=32):

    if not m:
        return None
    h, w = len(m), len(m[0])
    s = n / float(max(h, w))
    nh, nw = max(1, int(round(h * s))), max(1, int(round(w * s)))
    out = [[0] * n for _ in range(n)]
    oy, ox = (n - nh) // 2, (n - nw) // 2
    for y in range(nh):
        sy = min(h - 1, int(y / s))
        for x in range(nw):
            sx = min(w - 1, int(x / s))
            out[oy + y][ox + x] = m[sy][sx]
    return out


def iou(a, b):
    inter = union = 0
    for y in range(len(a)):
        ra, rb = a[y], b[y]
        for x in range(len(a)):
            pa, pb = ra[x], rb[x]
            if pa or pb:
                union += 1
                if pa and pb:
                    inter += 1
    return inter / union if union else 0.0


def shift(m, dx, dy):
    n = len(m)
    out = [[0] * n for _ in range(n)]
    for y in range(n):
        ny = y + dy
        if 0 <= ny < n:
            for x in range(n):
                nx = x + dx
                if 0 <= nx < n:
                    out[ny][nx] = m[y][x]
    return out


def candidate_boxes(pix, w, h):
    S = sat_map(pix)
    G = gray_map(pix)

    def boxsum(m):
        I = [[0] * (w + 1) for _ in range(h + 1)]
        for y in range(h):
            run = 0
            for x in range(w):
                run += m[y][x]
                I[y + 1][x + 1] = I[y][x + 1] + run
        return I
    I1, I2 = boxsum(G), boxsum([[v * v for v in row] for row in G])
    def rect(I, x0, y0, x1, y1):
        return I[y1][x1] - I[y0][x1] - I[y1][x0] + I[y0][x0]
    score = [[0.0] * w for _ in range(h)]
    r = 2
    for y in range(h):
        y0, y1 = max(0, y - r), min(h, y + r + 1)
        for x in range(w):
            x0, x1 = max(0, x - r), min(w, x + r + 1)
            n = (y1 - y0) * (x1 - x0)
            s1 = rect(I1, x0, y0, x1, y1)
            s2 = rect(I2, x0, y0, x1, y1)
            mean = s1 / n
            var = max(0.0, s2 / n - mean * mean)
            flat = max(0.0, 1.0 - math.sqrt(var) / 12.0)
            score[y][x] = (S[y][x] / 255.0) * flat
    vals = sorted(v for row in score for v in row)
    thr = vals[int(len(vals) * 0.985)]
    mask = [[1 if score[y][x] >= max(0.18, thr) else 0 for x in range(w)] for y in range(h)]

    m1 = [[0] * w for _ in range(h)]
    for y in range(h):
        for x in range(w):
            if mask[y][x]:
                for dy in (-1, 0, 1):
                    for dx in (-1, 0, 1):
                        ny, nx = y + dy, x + dx
                        if 0 <= ny < h and 0 <= nx < w:
                            m1[ny][nx] = 1
    m2 = [[0] * w for _ in range(h)]
    for y in range(h):
        for x in range(w):
            if m1[y][x]:
                ok = True
                for dy in (-1, 0, 1):
                    for dx in (-1, 0, 1):
                        ny, nx = y + dy, x + dx
                        if 0 <= ny < h and 0 <= nx < w and not m1[ny][nx]:
                            ok = False
                m2[y][x] = 1 if ok else 0
    comps = components(m2, w, h)
    out = []
    for c in comps:
        bw = c["x1"] - c["x0"]; bh = c["y1"] - c["y0"]
        if c["area"] < 120:
            continue
        if not (15 <= bh <= 60 and 12 <= bw <= 60):
            continue
        if not (0.35 <= bw / float(bh) <= 2.2):
            continue
        if c["y1"] > h - 26:
            continue
        out.append(c)
    out.sort(key=lambda c: -c["area"])
    keep = []
    for c in out:
        if all(abs(c["x0"] - k["x0"]) > 6 or abs(c["y0"] - k["y0"]) > 6 for k in keep):
            keep.append(c)
    return keep


def patch_mask(pix, S, box):
    x0, y0, x1, y1 = box["x0"], box["y0"], box["x1"], box["y1"]
    vals = [S[y][x] for y in range(y0, y1) for x in range(x0, x1)]
    t = otsu(vals)
    t = max(t, 60)
    m = [[1 if S[y][x] >= t else 0 for x in range(x0, x1)] for y in range(y0, y1)]
    return norm32(crop(m) or m)


def to_bits(m32):

    if m32 is None:
        return None
    out = []
    for row in m32:
        v = 0
        for x in range(len(row)):
            if row[x]:
                v |= 1 << x
        out.append(v)
    return tuple(out)


def iou_bits(a, b):
    inter = union = 0
    for i in range(32):
        x, y = a[i], b[i]
        inter += (x & y).bit_count()
        union += (x | y).bit_count()
    return inter / union if union else 0.0


def shift_bits(a, dx, dy):
    out = []
    for i in range(32):
        src = i - dy
        v = a[src] if 0 <= src < 32 else 0
        v = (v << dx) & 0xFFFFFFFF if dx >= 0 else v >> (-dx)
        out.append(v)
    return tuple(out)


def color_boxes(pix, w, h, keep_max=14):
    from collections import Counter
    bins = Counter()
    for y in range(h):
        row = pix[y]
        for x in range(w):
            r, g, b = row[x]
            bins[(r >> 4, g >> 4, b >> 4)] += 1
    total = w * h
    cands = []
    for key, cnt in bins.most_common(28):
        if cnt > total * 0.12 or cnt < 80:
            continue
        mask = [[1 if (pix[y][x][0] >> 4, pix[y][x][1] >> 4, pix[y][x][2] >> 4) == key else 0
                 for x in range(w)] for y in range(h)]
        m1 = [[0] * w for _ in range(h)]
        for y in range(h):
            for x in range(w):
                if mask[y][x]:
                    for dy in (-1, 0, 1):
                        for dx in (-1, 0, 1):
                            ny, nx = y + dy, x + dx
                            if 0 <= ny < h and 0 <= nx < w:
                                m1[ny][nx] = 1
        for c in components(m1, w, h):
            bw = c["x1"] - c["x0"]; bh = c["y1"] - c["y0"]
            if c["area"] < 110:
                continue
            if not (14 <= bh <= 62 and 11 <= bw <= 62):
                continue
            if not (0.3 <= bw / float(bh) <= 2.4):
                continue
            if c["y1"] > h - 26:
                continue
            fill = c["area"] / float(bw * bh)
            if not (0.15 <= fill <= 0.88):
                continue
            c["fill"] = fill
            c["cnt"] = cnt
            cands.append(c)
    cands.sort(key=lambda c: -c["area"])
    keep = []
    for c in cands:
        if all(abs(c["x0"] - k["x0"]) > 7 or abs(c["y0"] - k["y0"]) > 7 for k in keep):
            keep.append(c)
    return keep[:keep_max]


def ppm_write(path, pix, boxes=None, pts=None):
    w = len(pix[0]); h = len(pix)
    grid = [[list(px) for px in row] for row in pix]
    def dot(x, y, col):
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                nx, ny = x + dx, y + dy
                if 0 <= nx < w and 0 <= ny < h:
                    grid[ny][nx] = list(col)
    for b in boxes or []:
        for x in range(b["x0"], b["x1"]):
            dot(x, b["y0"], (0, 255, 0)); dot(x, b["y1"] - 1, (0, 255, 0))
        for y in range(b["y0"], b["y1"]):
            dot(b["x0"], y, (0, 255, 0)); dot(b["x1"] - 1, y, (0, 255, 0))
    for p in pts or []:
        for r in range(9):
            for a in range(360):
                pass
        for dy in range(-8, 9):
            for dx in range(-8, 9):
                if abs(dx * dx + dy * dy - 64) < 20:
                    nx, ny = p["x"] + dx, p["y"] + dy
                    if 0 <= nx < w and 0 <= ny < h:
                        grid[ny][nx] = [255, 0, 0]
    with open(path, "wb") as f:
        f.write(b"P6\n%d %d\n255\n" % (w, h))
        for row in grid:
            for (r, g, b) in row:
                f.write(bytes((r, g, b)))


def dev_boxes(pix, w, h, keep_max=12):

    D = [[0.0] * w for _ in range(h)]
    for y in range(h):
        for x in range(w):
            sr = sg = sb = 0; n = 0
            for dy in range(-2, 3):
                yy = y + dy
                if yy < 0 or yy >= h:
                    continue
                row = pix[yy]
                for dx in range(-2, 3):
                    xx = x + dx
                    if xx < 0 or xx >= w:
                        continue
                    R, G, B = row[xx]; sr += R; sg += G; sb += B; n += 1
            R, G, B = pix[y][x]
            D[y][x] = max(abs(R - sr / n), abs(G - sg / n), abs(B - sb / n))
    vals = sorted(v for row in D for v in row)
    cands = []
    for q in (0.93, 0.88, 0.82):
        thr = max(16.0, vals[int(len(vals) * q)])
        mask = [[1 if D[y][x] >= thr else 0 for x in range(w)] for y in range(h)]
        m1 = [[0] * w for _ in range(h)]
        for y in range(h):
            for x in range(w):
                if mask[y][x]:
                    for dy in (-2, -1, 0, 1, 2):
                        for dx in (-2, -1, 0, 1, 2):
                            ny, nx = y + dy, x + dx
                            if 0 <= ny < h and 0 <= nx < w:
                                m1[ny][nx] = 1
        for c in components(m1, w, h):
            bw = c["x1"] - c["x0"]; bh = c["y1"] - c["y0"]
            if c["area"] < 140:
                continue
            if not (15 <= bh <= 60 and 12 <= bw <= 60):
                continue
            if not (0.35 <= bw / float(bh) <= 2.2):
                continue
            if c["y1"] > h - 26:
                continue
            fill = c["area"] / float(bw * bh)
            if not (0.18 <= fill <= 0.92):
                continue
            c["fill"] = fill
            c["cnt"] = 0
            cands.append(c)
    cands.sort(key=lambda c: -c["area"])
    keep = []
    for c in cands:
        if all(abs(c["x0"] - k["x0"]) > 7 or abs(c["y0"] - k["y0"]) > 7 for k in keep):
            keep.append(c)
    return keep[:keep_max]


def merge_boxes(*lists, keep_max=16):
    pool = [b for lst in lists for b in lst]
    pool.sort(key=lambda c: -c["area"])
    keep = []
    for c in pool:
        if all(abs(c["x0"] - k["x0"]) > 7 or abs(c["y0"] - k["y0"]) > 7 for k in keep):
            keep.append(c)
    return keep[:keep_max]


def solve(words, png_path, font_paths=None, verbose=False, out_ppm=None):
    font_paths = font_paths or [r"C://Windows//Fonts//simhei.ttf",
                                r"C://Windows//Fonts//simkai.ttf",
                                r"C://Windows//Fonts//Deng.ttf"]
    w, h, pix = png_read(png_path)
    S = sat_map(pix)
    boxes = merge_boxes(color_boxes(pix, w, h, 10), dev_boxes(pix, w, h, 10))
    if verbose:
        print("boxes %d:" % len(boxes),
              [(b["x0"], b["y0"], b["x1"] - b["x0"], b["y1"] - b["y0"], round(b["fill"], 2))
               for b in boxes])
    if not boxes:
        return None, []
    patches = [to_bits(patch_mask(pix, S, b)) for b in boxes]

    ttfs = []
    for fp in font_paths:
        try:
            ttfs.append((os.path.basename(fp), TTF(fp)))
        except Exception as e:
            if verbose:
                print("font load failed", fp, e)


    tpl = []
    for name, t in ttfs:
        for size in (26, 30, 34, 38):
            for ang in (-20, -10, 0, 10, 20):
                gm = t.raster(ch=words[0], size=size, angle=ang) if False else None
    templates = {}          # (word, font, size, angle) -> bits
    for ch in words:
        for name, t in ttfs:
            for size in (26, 30, 34, 38):
                for ang in (-20, -10, 0, 10, 20):
                    gm = t.raster(ch, size, ang)
                    if not gm:
                        continue
                    b = to_bits(norm32(gm))
                    if b:
                        templates[(ch, name, size, ang)] = b

    SHIFTS = ((0, 0), (1, 0), (-1, 0), (0, 1), (0, -1))
    scores = [[0.0] * len(boxes) for _ in words]
    info = {}
    for wi, ch in enumerate(words):
        for ci, pm in enumerate(patches):
            if pm is None:
                continue
            best, bi = 0.0, None
            for (c2, name, size, ang), tb in templates.items():
                if c2 != ch:
                    continue
                for dx, dy in SHIFTS:
                    v = iou_bits(pm, shift_bits(tb, dx, dy))
                    if v > best:
                        best, bi = v, (name, size, ang, dx, dy)
            scores[wi][ci] = best
            info[(wi, ci)] = bi
            if verbose:
                print("   %s vs #%d -> %.3f %s" % (ch, ci, best, bi))

    best_assign, best_sum = None, -1
    for combo in itertools.permutations(range(len(boxes)), len(words)):
        s2 = sum(scores[wi][combo[wi]] for wi in range(len(words)))
        if s2 > best_sum:
            best_sum, best_assign = s2, combo
    if not best_assign:
        return None, boxes
    pts = []
    for wi in range(len(words)):
        b = boxes[best_assign[wi]]
        pts.append({"ch": words[wi], "x": (b["x0"] + b["x1"]) // 2,
                    "y": (b["y0"] + b["y1"]) // 2,
                    "score": round(scores[wi][best_assign[wi]], 3),
                    "info": info.get((wi, best_assign[wi]))})
    if out_ppm:
        ppm_write(out_ppm, pix, boxes, pts)
    return pts, boxes


if __name__ == "__main__":
    words = sys.argv[1].split(",")
    path = sys.argv[2]
    pts, boxes = solve(words, path, verbose=True)
    print("\nresult:")
    for p in pts or []:
        print("  %s -> (%d,%d) score=%s %s" % (p["ch"], p["x"], p["y"], p["score"], p["info"]))
