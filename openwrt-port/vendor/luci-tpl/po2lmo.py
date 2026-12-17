#!/usr/bin/env python3
"""po -> LuCI .lmo, byte compatible with luci-base src/po2lmo.c (25.12).

  po2lmo.py <in.po> <out.lmo>

Format: the translated strings (each padded to 4 bytes), then the index
(key_id, val_id, offset, length; big endian uint32, sorted by key_id), then
the offset of the index. key_id = SuperFastHash of the msgid (with
"ctx\\1" prefix / "\\2N" plural suffix like po2lmo), val_id = number of
plural forms (0 = none). LuCI loads every /usr/lib/lua/luci/i18n/*.<lang>.lmo.
"""
import struct
import sys


def sfh_hash(data, init):
    m = 0xffffffff
    h = init & m
    n = len(data)
    if n == 0:
        return 0
    rem = n & 3
    i = 0
    get16 = lambda k: data[k] | (data[k + 1] << 8)
    sc = lambda b: b - 256 if b > 127 else b
    for _ in range(n >> 2):
        h = (h + get16(i)) & m
        tmp = ((get16(i + 2) << 11) ^ h) & m
        h = ((h << 16) ^ tmp) & m
        i += 4
        h = (h + (h >> 11)) & m
    if rem == 3:
        h = (h + get16(i)) & m
        h ^= (h << 16) & m
        h ^= (sc(data[i + 2]) << 18) & m
        h = (h + (h >> 11)) & m
    elif rem == 2:
        h = (h + get16(i)) & m
        h ^= (h << 11) & m
        h = (h + (h >> 17)) & m
    elif rem == 1:
        h = (h + sc(data[i])) & m
        h ^= (h << 10) & m
        h = (h + (h >> 1)) & m
    h ^= (h << 3) & m
    h = (h + (h >> 5)) & m
    h ^= (h << 4) & m
    h = (h + (h >> 17)) & m
    h ^= (h << 25) & m
    h = (h + (h >> 6)) & m
    return h


def extract(line):
    """po2lmo.c extract_string(): text between the quotes, \\" and \\\\
    unescaped, other escapes kept as they are."""
    if line.startswith(b'#'):
        return None
    out = bytearray()
    start = line.find(b'"')
    if start < 0:
        return None
    esc = False
    for c in line[start + 1:]:
        if esc:
            if c in (0x22, 0x5c):
                out[-1] = c
            else:
                out.append(c)
            esc = False
        elif c == 0x5c:
            out.append(c)
            esc = True
        elif c != 0x22:
            out.append(c)
        else:
            return bytes(out)
    return None


def parse(path):
    """Message boundaries exactly like po2lmo.c main(): a msgctxt or msgid
    line (or EOF) ends the previous message if it has an id or a value.
    Empty strings stay None (po2lmo only allocates for non-empty text)."""
    msgs = []
    new = lambda: {'ctxt': None, 'id': None, 'id_plural': None,
                   'val': {}, 'plural': -1}
    msg = new()
    cur = None
    lines = open(path, 'rb').read().split(b'\n')
    for i in range(len(lines) + 1):
        eof = i == len(lines)
        line = b'' if eof else lines[i] + b'\n'
        if line.startswith(b'msgctxt "'):
            if msg['id'] is not None or msg['val'].get(0) is not None:
                msgs.append(msg)
                msg = new()
            msg['ctxt'] = None
            cur = ('ctxt',)
        elif eof or line.startswith(b'msgid "'):
            if msg['id'] is not None or msg['val'].get(0) is not None:
                msgs.append(msg)
                msg = new()
            msg['id'] = None
            cur = ('id',)
        elif line.startswith(b'msgid_plural "'):
            msg['id_plural'] = None
            cur = ('id_plural',)
        elif line.startswith(b'msgstr "') or line.startswith(b'msgstr['):
            n = int(line[7:line.index(b']')]) if line[6:7] == b'[' else 0
            if n >= 10:
                sys.exit('Too many plural forms')
            msg['plural'] = n
            msg['val'][n] = None
            cur = ('val', n)
        if eof:
            break
        if cur:
            t = extract(line)
            if t:
                if cur[0] == 'val':
                    msg['val'][cur[1]] = (msg['val'][cur[1]] or b'') + t
                else:
                    msg[cur[0]] = (msg[cur[0]] or b'') + t
    return msgs


def compile_po(src, dst):
    body = bytearray()
    index = []
    for m in parse(src):
        vals = m.get('val', {})
        if m['id'] is not None and vals.get(0) is not None:
            for i in range(m['plural'] + 1):
                v = vals.get(i)
                if v is None:
                    continue
                if m['ctxt'] is not None and m['id_plural'] is not None:
                    key = m['ctxt'] + b'\1' + m['id'] + b'\2%d' % i
                elif m['ctxt'] is not None:
                    key = m['ctxt'] + b'\1' + m['id']
                elif m['id_plural'] is not None:
                    key = m['id'] + b'\2%d' % i
                else:
                    key = m['id']
                kid = sfh_hash(key, len(key))
                vid = sfh_hash(v, len(v))
                if kid != vid:
                    index.append((kid, m['plural'] + 1, len(body), len(v)))
                    body += v + b'\0' * ((4 - len(v) % 4) % 4)
        elif vals.get(0) is not None:
            # header: only Plural-Forms is kept (key 0)
            for f in vals[0].split(b'\\n'):
                if f.lower().startswith(b'plural-forms: '):
                    f = f[14:]
                    index.append((0, 0, len(body), len(f)))
                    body += f + b'\0' * ((4 - len(f) % 4) % 4)
                    break
    index.sort(key=lambda e: e[0])
    out = bytes(body) + b''.join(struct.pack('>IIII', *e) for e in index)
    out += struct.pack('>I', len(body))
    open(dst, 'wb').write(out)
    return len(index)


if __name__ == '__main__':
    n = compile_po(sys.argv[1], sys.argv[2])
    print('%s: %d entries' % (sys.argv[2], n))
