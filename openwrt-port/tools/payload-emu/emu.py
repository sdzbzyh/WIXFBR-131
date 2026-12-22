#!/usr/bin/env python3
"""Boot ubkk.elf under Unicorn against the vendor U-Boot in U7.bin and browse it.

    pip install unicorn pyelftools
    python3 openwrt-port/tools/payload-emu/emu.py [path/to/ubkk.elf]

Runs the real ubkk_main (self-test, net config, service loop). A scripted PC
sends ARP, then fetches pages and one partition backup over parallel TCP
connections, padding short frames like a NIC and delaying ACKs. Unicorn traps
unaligned loads like the real CPU. Exit status 0 only if every response arrives
intact. A failing run takes about two minutes (instruction limit).

Limits: the DMA engine and the MAC's unicast filter are models (inferred from
the vendor U-Boot and bcmlan.ko), and `sf`/`printenv` are stubbed. This checks
the payload's software path only, NOT whether frames reach a real wire.
"""
import re
import struct
import sys
from pathlib import Path

from elftools.elf.elffile import ELFFile
from unicorn import (Uc, UcError, UC_ARCH_MIPS, UC_MODE_MIPS32, UC_MODE_BIG_ENDIAN,
                     UC_HOOK_CODE, UC_HOOK_MEM_WRITE)
from unicorn.mips_const import (UC_MIPS_REG_0, UC_MIPS_REG_A0, UC_MIPS_REG_A1,
                                UC_MIPS_REG_A2, UC_MIPS_REG_A3, UC_MIPS_REG_GP,
                                UC_MIPS_REG_PC, UC_MIPS_REG_RA, UC_MIPS_REG_SP,
                                UC_MIPS_REG_T9, UC_MIPS_REG_V0)

ROOT = Path(__file__).resolve().parents[3]
FSDATA = ROOT / 'openwrt-port/uboot-payload/src/vendor_failsafe/fsdata'
PAGES = {'/': None, '/style.css': 'style.css', '/main.js': 'main.js', '/sysinfo': None,
         '/backup': None}
BACKUP = {'mode': 'full', 'target': 'smem:env'}     # as backup.html posts it
ENV_OFF, ENV_SIZE = 0xF80000, 0x40000

U7_BASE = 0x9CFFA958            # vendor U-Boot: VA = U7.bin offset + U7_BASE
VEND_GP = 0x9DC34620
TXD, TXB = 0xBFB01000, 0xBFB10000
RXD, RXB = 0xBFB08000, 0xBFB80000
STOP = 0x9E6FFF00
PC_MAC, DUT_MAC = bytes.fromhex('a0b1c2d3e4f5'), bytes.fromhex('001d8845ca4d')
PC_IP, DUT_IP = bytes([192, 168, 15, 2]), bytes([192, 168, 15, 1])


class Machine:
    def __init__(self, elf_path):
        uc = self.uc = Uc(UC_ARCH_MIPS, UC_MODE_MIPS32 + UC_MODE_BIG_ENDIAN)
        for start, size in ((0x0F000000, 0x10000),     # MMIO 0xAF000000
                            (0x1B000000, 0x100000),    # vendor heap (eth dev)
                            (0x1DB00000, 0x1300000),   # stack, vendor, payload
                            (0x1FB00000, 0x100000),    # DMA SRAM
                            (0x1FC00000, 0x10000)):    # 0xBFC00000
            uc.mem_map(start, size)
        self.flash = (ROOT / 'U7.bin').read_bytes()
        self.w8(0x9DBF0000, self.flash[0x9DBF0000 - U7_BASE:0x9DE00000 - U7_BASE])
        self.log, self.wire = [], []
        self.clock, self.tx_cur = 0, TXD + 4 * 32

        with open(elf_path, 'rb') as f:
            elf = ELFFile(f)
            for seg in elf.iter_segments():
                if seg['p_type'] == 'PT_LOAD':
                    self.w8(seg['p_vaddr'], seg.data())
            symtab = elf.get_section_by_name('.symtab')
            self.sym = {s.name: s['st_value'] for s in symtab.iter_symbols() if s.name}
            text = elf.get_section_by_name('.text')
            code, base = text.data(), text['sh_addr']

        # "mfc0 rt, $9" (CP0 Count) reads a virtual clock.
        for off in range(0, len(code) - 3, 4):
            word = struct.unpack_from('>I', code, off)[0]
            if word & 0xFFE0FFFF == 0x40004800:
                self.hook(base + off, self._mfc0, (word >> 16) & 31)
        self.hook(0x9DC0D470, self._printf)
        self.hook(self.sym['run_command'], self._run_command)
        uc.hook_add(UC_HOOK_MEM_WRITE, self._mmio, None, 0x0F002080, 0x0F0020A0)

        # Vendor driver state as a finished tftp session leaves it.
        dev = 0x9B0601D8
        for va, value in ((0x9DC34000, TXD), (0x9DC33FE0, TXB), (0x9DC33FDC, 5),
                          (0x9DC33FE4, 3), (0x9DC2DFB0, 0), (0x9DC2D2E8, dev),
                          (dev + 0x20, 0x9DC1F684), (dev + 0x24, 0x9DC1F2DC),
                          (dev + 0x28, 0x9DC1F504), (dev + 0x2C, 0x9DC1F174),
                          (0xAF002094, TXD),
                          # Unicast filter: assume the vendor's MAC differs from
                          # the env lanaddr the payload advertises.
                          (0xAF002844, 0x001D), (0xAF002840, 0x881F93B9)):
            self.w32(va, value)

    def r8(self, va, n):
        return bytes(self.uc.mem_read(va & 0x1FFFFFFF, n))

    def r32(self, va):
        return struct.unpack('>I', self.r8(va, 4))[0]

    def w8(self, va, data):
        self.uc.mem_write(va & 0x1FFFFFFF, bytes(data))

    def w32(self, va, value):
        self.w8(va, struct.pack('>I', value))

    def cstr(self, va):
        return self.r8(va, 2048).split(b'\0')[0].decode('utf-8', 'replace')

    def hook(self, va, fn, arg=None):
        self.uc.hook_add(UC_HOOK_CODE, fn, arg, va, va)

    def ret(self, value):
        self.uc.reg_write(UC_MIPS_REG_V0, value)
        self.uc.reg_write(UC_MIPS_REG_PC, self.uc.reg_read(UC_MIPS_REG_RA))

    def _mfc0(self, uc, addr, size, rt):
        self.clock = (self.clock + 16) & 0xFFFFFFFF
        uc.reg_write(UC_MIPS_REG_0 + rt, self.clock)
        uc.reg_write(UC_MIPS_REG_PC, addr + 4)

    def _printf(self, uc, addr, size, _):
        a = [uc.reg_read(r) for r in (UC_MIPS_REG_A0, UC_MIPS_REG_A1, UC_MIPS_REG_A2, UC_MIPS_REG_A3)]
        sp = uc.reg_read(UC_MIPS_REG_SP)
        args = iter(a[1:] + [self.r32(sp + 16 + 4 * i) for i in range(8)])

        def fmt(m):
            flags, width, conv = m.groups()
            if conv == '%':
                return '%'
            v = next(args)
            if conv == 's':
                return self.cstr(v)
            if conv == 'c':
                return chr(v & 255)
            if conv in 'di' and v >> 31:
                v -= 1 << 32
            return ('%' + flags + width + {'u': 'd', 'i': 'd', 'p': 'x'}.get(conv, conv)) % v
        text = re.sub(r'%([#0-]*)(\d*)l*([%sdiuxXcp])', fmt, self.cstr(a[0]))
        self.log.append(text)
        self.ret(len(text))

    def _run_command(self, uc, addr, size, _):
        args = self.cstr(uc.reg_read(UC_MIPS_REG_A0)).split()
        if args[:2] == ['sf', 'read']:          # no SPI controller: serve U7.bin
            dst, off, n = (int(x, 16) for x in args[2:5])
            self.w8(dst, self.flash[off:off + n])
        elif args[:2] != ['sf', 'probe'] and args[:1] != ['printenv']:
            raise AssertionError(f'unexpected command: {args}')
        self.ret(0)

    def _mmio(self, uc, access, addr, size, value, _):
        if addr == 0x0F002094 and value:        # start at this descriptor
            self._send(value)
        elif addr == 0x0F002084 and value & 1:  # resume: follow the link chain
            nxt = self.r32(self.tx_cur)
            for _ in range(40):
                if not nxt:
                    break
                self._send(nxt)
                nxt = self.r32(nxt)

    def _send(self, desc):
        d = self.r8(desc, 12)
        self.wire.append(self.r8(struct.unpack('>I', d[4:8])[0], struct.unpack('>H', d[10:12])[0]))
        self.w8(desc + 20, b'\x40')
        self.tx_cur = desc


def csum(data):
    data += b'\0' * (len(data) & 1)
    s = sum(struct.unpack(f'>{len(data) // 2}H', data))
    while s >> 16:
        s = (s & 0xFFFF) + (s >> 16)
    return ~s & 0xFFFF


def pad(frame):
    return frame + b'\0' * (60 - len(frame))    # sending NIC pads short frames


def arp_request():
    arp = struct.pack('>HHBBH6s4s6s4s', 1, 0x0800, 6, 4, 1, PC_MAC, PC_IP, b'\0' * 6, DUT_IP)
    return pad(b'\xff' * 6 + PC_MAC + b'\x08\x06' + arp)


def request(path):
    if path != '/backup':
        return f'GET {path} HTTP/1.1\r\nHost: 192.168.15.1\r\n\r\n'.encode()
    body = ''.join(f'--xyz\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'
                   for k, v in BACKUP.items()) + '--xyz--\r\n'
    return (f'POST {path} HTTP/1.1\r\nHost: 192.168.15.1\r\n'
            'Content-Type: multipart/form-data; boundary=xyz\r\n'
            f'Content-Length: {len(body)}\r\n\r\n{body}').encode()


class Conn:
    def __init__(self, sport, path):
        self.sport, self.path = sport, path
        self.seq, self.rcv = sport * 7, None
        self.body, self.unacked, self.closed = b'', 0, False

    def seg(self, flags, payload=b'', opts=b''):
        tcp = struct.pack('>HHIIBBHHH', self.sport, 80, self.seq, self.rcv or 0,
                          (20 + len(opts)) << 2, flags, 64240, 0, 0) + opts + payload
        pseudo = PC_IP + DUT_IP + struct.pack('>BBH', 0, 6, len(tcp))
        tcp = tcp[:16] + struct.pack('>H', csum(pseudo + tcp)) + tcp[18:]
        ip = struct.pack('>BBHHHBBH4s4s', 0x45, 0, 20 + len(tcp), 1, 0x4000, 128, 6, 0, PC_IP, DUT_IP)
        ip = ip[:10] + struct.pack('>H', csum(ip)) + ip[12:]
        return pad(DUT_MAC + PC_MAC + b'\x08\x00' + ip + tcp)


class Browser:
    SYN_OPTS = bytes([2, 4, 5, 0xB4, 1, 3, 3, 8, 1, 1, 4, 2])    # as Windows sends

    def __init__(self, machine):
        self.m = machine
        self.queue = [arp_request()]
        self.conns = {}
        self.rx_idx, self.seen, self.idle = 3, 0, 0
        self.arp_ok = False

    def on_poll(self, uc, addr, size, _):
        """Called at each net_poll_direct(): the far end of the cable."""
        m = self.m
        self.idle += 1
        for frame in m.wire[self.seen:]:
            self.receive(frame)
            self.idle = 0
        self.seen = len(m.wire)
        if self.idle > 200:                     # delayed-ACK timer
            self.idle = 0
            for c in self.conns.values():
                if c.unacked:
                    c.unacked = 0
                    self.queue.append(c.seg(0x10))
        d = RXD + self.rx_idx * 32
        if self.queue and m.r8(d + 20, 1)[0] & 0xF0 != 0xB0:
            frame = self.queue.pop(0)
            station = m.r8(0xAF002846, 2) + m.r8(0xAF002840, 4)
            if not frame[0] & 1 and frame[:6] != station:
                return                          # the MAC drops it
            buf = RXB + self.rx_idx * 1600
            m.w8(buf, frame + b'\0' * 4)        # FCS
            m.w32(d + 4, buf)
            m.w8(d + 10, struct.pack('>H', len(frame) + 4))
            m.w8(d + 20, b'\xb0')
            self.rx_idx = (self.rx_idx + 1) % 40
        if self.conns and not self.queue and all(c.closed for c in self.conns.values()):
            uc.emu_stop()

    def receive(self, f):
        if f[12:14] == b'\x08\x06':
            if f[20:22] == b'\0\x02' and f[22:28] == DUT_MAC and not self.arp_ok:
                self.arp_ok = True
                for i, path in enumerate(PAGES):
                    c = self.conns[40000 + i] = Conn(40000 + i, path)
                    self.queue.append(c.seg(0x02, opts=self.SYN_OPTS))
                    c.seq += 1
            return
        ip = f[14:]
        total = struct.unpack('>H', ip[2:4])[0]
        tcp = ip[20:total]
        assert csum(ip[:20]) == 0, 'bad IP checksum from payload'
        assert csum(ip[12:20] + struct.pack('>BBH', 0, 6, len(tcp)) + tcp) == 0, 'bad TCP checksum'
        _, dport, seq, _, off, flags = struct.unpack('>HHIIBB', tcp[:14])
        data = tcp[(off >> 4) * 4:]
        c = self.conns[dport]
        if flags & 0x12 == 0x12:                # SYN-ACK
            if c.rcv is None:
                c.rcv = seq + 1
                req = request(c.path)
                self.queue += [c.seg(0x10), c.seg(0x18, req)]
                c.seq += len(req)
            else:
                self.queue.append(c.seg(0x10))
            return
        if c.rcv is None:
            return
        if data:
            if seq == c.rcv:
                c.body += data
                c.rcv += len(data)
                c.unacked += 1
            if seq + len(data) != c.rcv or c.unacked >= 2:
                c.unacked = 0
                self.queue.append(c.seg(0x10))
        if flags & 1 and seq + len(data) == c.rcv and not c.closed:
            c.closed = True
            c.rcv += 1
            self.queue.append(c.seg(0x11))
            c.seq += 1


def main():
    elf = sys.argv[1] if len(sys.argv) > 1 else ROOT / 'openwrt-port/uboot-payload/build/ubkk.elf'
    m = Machine(elf)
    pc = Browser(m)
    entry = m.sym['ubkk_main']
    m.hook(m.sym['net_poll_direct'], pc.on_poll)
    for reg, value in ((UC_MIPS_REG_SP, 0x9DBE0000), (UC_MIPS_REG_GP, VEND_GP),
                       (UC_MIPS_REG_A0, 1), (UC_MIPS_REG_A1, 0),
                       (UC_MIPS_REG_RA, STOP), (UC_MIPS_REG_T9, entry)):
        m.uc.reg_write(reg, value)
    fault = None
    try:
        m.uc.emu_start(entry, STOP, count=600_000_000)
    except UcError as e:
        fault = e

    print(''.join(m.log)[-3000:])
    print(f'--- ARP reply: {pc.arp_ok}, frames on wire: {len(m.wire)}, CPU fault: {fault}')
    ok = pc.arp_ok and not fault and bool(pc.conns)
    for c in pc.conns.values():
        head, _, body = c.body.partition(b'\r\n\r\n')
        status = head.split(b'\r\n')[0].decode()
        length = re.search(rb'Content-Length: (\d+)', head)
        good = c.closed and status.endswith('200 OK') and length and len(body) == int(length[1])
        if good and PAGES[c.path]:
            good = body == (FSDATA / PAGES[c.path]).read_bytes()
        if good and c.path == '/backup':
            good = body == m.flash[ENV_OFF:ENV_OFF + ENV_SIZE]
        ok = ok and bool(good)
        print(f"{'ok  ' if good else 'FAIL'} {c.path:11s} {status:16s} {len(body)} bytes")
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
