#!/usr/bin/env python3
"""Run ubkk.elf under Unicorn against the vendor U-Boot in U7.bin and use it.

    pip install unicorn pyelftools
    python3 openwrt-port/tools/payload-emu/emu.py [path/to/ubkk.elf]

The real ubkk_main runs (self-test, net config, service loop). The vendor
U-Boot's own find_cmd/setenv code runs natively against a modelled gd/env_ptr;
`sf` (NOR semantics: program only clears bits), saveenv and reset are modelled.
A scripted PC drives ARP, DHCP, HTTP (parallel page loads, backups, env edits,
PIN unlock, two-step uploads, error paths, a vanishing client) and telnet.
Unicorn traps unaligned loads like the real CPU. Exit status 0 only if every
check passes.

Limits: the DMA engine and the MAC's unicast filter are models (inferred from
the vendor U-Boot and bcmlan.ko); flash and CP0 timing are not real. This
checks the payload's software path only, NOT real wires or real flash.
"""
import binascii
import hashlib
import json
import os
import re
import struct
import sys
import time
from pathlib import Path

from elftools.elf.elffile import ELFFile
from unicorn import (Uc, UcError, UC_ARCH_MIPS, UC_MODE_MIPS32, UC_MODE_BIG_ENDIAN,
                     UC_HOOK_CODE, UC_HOOK_MEM_WRITE)
from unicorn.mips_const import (UC_MIPS_REG_0, UC_MIPS_REG_A0, UC_MIPS_REG_A1,
                                UC_MIPS_REG_A2, UC_MIPS_REG_A3, UC_MIPS_REG_GP,
                                UC_MIPS_REG_K0, UC_MIPS_REG_PC, UC_MIPS_REG_RA,
                                UC_MIPS_REG_SP, UC_MIPS_REG_T9, UC_MIPS_REG_V0)

ROOT = Path(__file__).resolve().parents[3]
FSDATA = ROOT / 'openwrt-port/uboot-payload/src/vendor_failsafe/fsdata'

U7_BASE = 0x9CFFA958            # vendor U-Boot: VA = U7.bin offset + U7_BASE
VEND_GP = 0x9DC34620
TXD, TXB = 0xBFB01000, 0xBFB10000
RXD, RXB = 0xBFB08000, 0xBFB80000
STOP = 0x9E6FFF00
GD, BD, ENVT = 0x9B000100, 0x9B000200, 0x9B040000
ENV_PTR_VAR = 0x9DC33F24
VA_PUTS, VA_PRINTF, VA_PRINTENV = 0x9DC0D3E4, 0x9DC0D470, 0x9DC0C5F4
VA_SAVEENV, VA_SF, VA_RESET = 0x9DC0BD98, 0x9DC10DB0, 0x9DC1EE68
SECTOR = 0x40000
PC_MAC, DUT_MAC = bytes.fromhex('a0b1c2d3e4f5'), bytes.fromhex('001d8845ca4d')
PC_IP, DUT_IP = bytes([192, 168, 15, 2]), bytes([192, 168, 15, 1])
MSS = 1460
SECRETS = {'clientcert', 'clientkey', 'serial', 'WifiCalData'}   # never log these


# ---------------------------------------------------------------- machine ----
class Machine:
    def __init__(self, elf_path):
        uc = self.uc = Uc(UC_ARCH_MIPS, UC_MODE_MIPS32 + UC_MODE_BIG_ENDIAN)
        for start, size in ((0x0F000000, 0x10000),     # MMIO 0xAF000000
                            (0x1B000000, 0x100000),    # vendor heap: eth dev, gd, env
                            (0x1DB00000, 0x1700000),   # stack, vendor, payload, upload
                            (0x1FB00000, 0x100000),    # DMA SRAM
                            (0x1FC00000, 0x10000)):    # 0xBFC00000
            uc.mem_map(start, size)
        self.u7 = (ROOT / 'U7.bin').read_bytes()
        # chip0 = U7.bin; chip1 (not dumped) = a recognisable pattern
        self.flash = bytearray(self.u7) + bytearray(b'\xa5') * 0x1000000
        self.w8(0x9DBF0000, self.u7[0x9DBF0000 - U7_BASE:0x9DE00000 - U7_BASE])
        self.log, self.wire, self.sf_log = [], [], []
        self.saves = 0
        self.reset_seen = False
        self.clock, self.tx_cur = 0, TXD + 4 * 32
        self.last_mfc0, self.step = None, 16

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
        for va, fn in ((VA_PRINTF, self._printf), (VA_PUTS, self._puts),
                       (VA_SF, self._do_sf), (VA_SAVEENV, self._do_saveenv),
                       (VA_RESET, self._do_reset), (VA_PRINTENV, self._do_printenv)):
            self.hook(va, fn)

        # Vendor U-Boot state: gd, bd, relocated env (active copy of U7.bin).
        self.w8(ENVT, self.u7[0xF80000:0xF80000 + 0x20000])
        for va, value in ((GD + 0x00, BD), (GD + 0x04, 1), (GD + 0x18, ENVT + 5),
                          (GD + 0x1C, 1), (ENV_PTR_VAR, ENVT)):
            self.w32(va, value)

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

    # memory helpers
    def r8(self, va, n):
        return bytes(self.uc.mem_read(va & 0x1FFFFFFF, n))

    def r32(self, va):
        return struct.unpack('>I', self.r8(va, 4))[0]

    def w8(self, va, data):
        self.uc.mem_write(va & 0x1FFFFFFF, bytes(data))

    def w32(self, va, value):
        self.w8(va, struct.pack('>I', value))

    def cstr(self, va, limit=2048):
        out = b''
        while len(out) < limit:
            chunk = self.r8(va + len(out), 64)
            i = chunk.find(b'\0')
            if i >= 0:
                return (out + chunk[:i]).decode('utf-8', 'replace')
            out += chunk
        return out.decode('utf-8', 'replace')

    def env(self, at=ENVT):
        """vendor env as dict (checks CRC)"""
        blob = self.r8(at, 0x20000)
        assert struct.unpack('>I', blob[:4])[0] == binascii.crc32(blob[5:]), 'env CRC broken'
        return parse_env(blob[5:])

    def hook(self, va, fn, arg=None):
        self.uc.hook_add(UC_HOOK_CODE, fn, arg, va, va)

    def ret(self, value):
        self.uc.reg_write(UC_MIPS_REG_V0, value)
        self.uc.reg_write(UC_MIPS_REG_PC, self.uc.reg_read(UC_MIPS_REG_RA))

    def text(self):
        return ''.join(self.log)

    # hooks
    def _mfc0(self, uc, addr, size, rt):
        # spin loops (udelay, waits) read the same site back to back: speed up
        self.step = min(self.step * 2, 1 << 22) if addr == self.last_mfc0 else 16
        self.last_mfc0 = addr
        self.clock = (self.clock + self.step) & 0xFFFFFFFF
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

    def _puts(self, uc, addr, size, _):
        self.log.append(self.cstr(uc.reg_read(UC_MIPS_REG_A0)))
        self.ret(0)

    def _args(self):
        argc = self.uc.reg_read(UC_MIPS_REG_A2)
        argv = self.uc.reg_read(UC_MIPS_REG_A3)
        return [self.cstr(self.r32(argv + 4 * i)) for i in range(argc)]

    def _do_sf(self, uc, addr, size, _):
        args = self._args()
        self.sf_log.append(args[1:])
        op = args[1]
        if op == 'probe':
            pass
        elif op in ('read', 'write'):
            ram, off, n = (int(x, 16) for x in args[2:5])
            assert n > 0 and off + n <= len(self.flash), args
            if op == 'read':
                self.w8(ram, self.flash[off:off + n])
            else:
                data = self.r8(ram, n)
                old = self.flash[off:off + n]
                self.flash[off:off + n] = bytes(x & y for x, y in zip(old, data))
        elif op == 'erase':
            off, n = (int(x, 16) for x in args[2:4])
            assert n > 0 and off % SECTOR == 0 and n % SECTOR == 0, f'unsafe erase {args}'
            assert off + n <= 0x1000000, f'erase outside chip0 {args}'
            self.flash[off:off + n] = b'\xff' * n
        else:
            raise AssertionError(f'unexpected sf {args}')
        self.ret(0)

    def _do_saveenv(self, uc, addr, size, _):
        blob = bytearray(self.r8(ENVT, 0x20000))
        a_active = self.flash[0xF80004] == 1
        dst, other = (0xFA0000, 0xF80000) if a_active else (0xF80000, 0xFA0000)
        blob[4] = 1
        self.flash[dst:dst + 0x20000] = blob
        self.flash[other + 4] = 0
        self.saves += 1
        self.ret(0)

    def saved_env(self):
        off = 0xF80000 if self.flash[0xF80004] == 1 else 0xFA0000
        blob = bytes(self.flash[off:off + 0x20000])
        assert struct.unpack('>I', blob[:4])[0] == binascii.crc32(blob[5:]), 'saved env CRC'
        return parse_env(blob[5:])

    def _do_printenv(self, uc, addr, size, _):
        for k, v in self.env().items():
            self.log.append(f'{k}={"<redacted>" if k in SECRETS else v}\n')
        self.ret(0)

    def _do_reset(self, uc, addr, size, _):
        self.reset_seen = True
        uc.emu_stop()

    def mmio(self, uc, access, addr, size, value, _):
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


def parse_env(data):
    out = {}
    for item in data.split(b'\0\0')[0].split(b'\0'):
        if item:
            k, _, v = item.partition(b'=')
            out[k.decode('latin1')] = v.decode('latin1')
    return out


# ---------------------------------------------------------------- frames -----
def csum(data):
    data += b'\0' * (len(data) & 1)
    s = sum(struct.unpack(f'>{len(data) // 2}H', data))
    while s >> 16:
        s = (s & 0xFFFF) + (s >> 16)
    return ~s & 0xFFFF


def pad(frame):
    return frame + b'\0' * (60 - len(frame))    # sending NIC pads short frames


def ipv4(src, dst, proto, payload):
    ip = struct.pack('>BBHHHBBH4s4s', 0x45, 0, 20 + len(payload), 1, 0x4000, 128, proto, 0, src, dst)
    return ip[:10] + struct.pack('>H', csum(ip)) + ip[12:] + payload


def arp_request():
    arp = struct.pack('>HHBBH6s4s6s4s', 1, 0x0800, 6, 4, 1, PC_MAC, PC_IP, b'\0' * 6, DUT_IP)
    return pad(b'\xff' * 6 + PC_MAC + b'\x08\x06' + arp)


def dhcp_discover():
    bootp = struct.pack('>BBBBIHH4s4s4s4s6s10s192sI', 1, 1, 6, 0, 0x55AA1234, 0, 0x8000,
                        b'\0' * 4, b'\0' * 4, b'\0' * 4, b'\0' * 4, PC_MAC, b'', b'',
                        0x63825363) + bytes([53, 1, 1, 55, 4, 1, 3, 6, 15, 255])
    udp = struct.pack('>HHHH', 68, 67, 8 + len(bootp), 0) + bootp
    return b'\xff' * 6 + PC_MAC + b'\x08\x00' + ipv4(b'\0' * 4, b'\xff' * 4, 17, udp)


def multipart(fields, boundary='xyzBOUNDARY'):
    out = b''
    for name, value, filename in fields:
        disp = f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"'
        if filename is not None:
            disp += f'; filename="{filename}"\r\nContent-Type: application/octet-stream'
        out += disp.encode() + b'\r\n\r\n' + value + b'\r\n'
    out += f'--{boundary}--\r\n'.encode()
    return f'multipart/form-data; boundary={boundary}', out


def http(method, path, fields=None, raw_body=None, ctype=None, length=None):
    body = raw_body or b''
    if fields is not None:
        ctype, body = multipart(fields)
    head = f'{method} {path} HTTP/1.1\r\nHost: 192.168.15.1\r\nAccept-Encoding: gzip\r\n'
    if ctype:
        head += f'Content-Type: {ctype}\r\n'
    if method == 'POST':
        head += f'Content-Length: {len(body) if length is None else length}\r\n'
    return (head + '\r\n').encode() + body


# ---------------------------------------------------------------- client -----
class Conn:
    SYN_OPTS = bytes([2, 4, 5, 0xB4, 1, 3, 3, 8, 1, 1, 4, 2])    # as Windows sends
    next_port = 40000

    def __init__(self, data, port=80, split=None, stall_at=None, rst_at=None, keep=False):
        Conn.next_port += 1
        self.sport, self.dport = Conn.next_port, port
        self.data, self.split, self.stall_at, self.rst_at = data, split, stall_at, rst_at
        self.keep = keep                    # telnet: done when `until` seen
        self.until = None
        self.isn = self.sport * 977
        self.snd_una = self.snd_nxt = 0     # offsets into data
        self.rcv = None
        self.win = 0
        self.recv = bytearray()
        self.done = self.reset = False
        self.unacked = 0
        self.stall = 0

    def seg(self, flags, seq_off, payload=b'', opts=b''):
        seq = self.isn + 1 + seq_off if not flags & 0x02 else self.isn
        tcp = struct.pack('>HHIIBBHHH', self.sport, self.dport, seq & 0xFFFFFFFF,
                          (self.rcv or 0) & 0xFFFFFFFF, (20 + len(opts)) << 2, flags,
                          64240, 0, 0) + opts + payload
        pseudo = PC_IP + DUT_IP + struct.pack('>BBH', 0, 6, len(tcp))
        tcp = tcp[:16] + struct.pack('>H', csum(pseudo + tcp)) + tcp[18:]
        return pad(DUT_MAC + PC_MAC + b'\x08\x00' + ipv4(PC_IP, DUT_IP, 6, tcp))

    def syn(self):
        return self.seg(0x02, 0, opts=self.SYN_OPTS)

    def pump(self, queue):
        """send as much request data as the server window allows"""
        if self.rcv is None or self.done or self.stall_at == 0:
            return
        limit = len(self.data) if self.stall_at is None else min(len(self.data), self.stall_at)
        while self.snd_nxt < limit:
            n = min(MSS, limit - self.snd_nxt)
            if self.split and self.snd_nxt == 0:
                n = min(n, self.split)
            if self.snd_nxt + n - self.snd_una > max(self.win, MSS):
                break
            chunk = self.data[self.snd_nxt:self.snd_nxt + n]
            queue.append(self.seg(0x18, self.snd_nxt, chunk))
            self.snd_nxt += n

    def receive(self, seq, ack, flags, wnd, data, queue):
        if flags & 0x04:                            # RST
            self.done = self.reset = True
            return
        if flags & 0x12 == 0x12:                    # SYN-ACK
            if self.rcv is None:
                self.rcv = seq + 1
            self.win = wnd
            queue.append(self.seg(0x10, 0))
            return
        if self.rcv is None:
            return
        self.win = wnd
        if flags & 0x10:
            off = (ack - self.isn - 1) & 0xFFFFFFFF
            if self.snd_una < off <= len(self.data) + 1:
                self.snd_una = min(off, len(self.data))
                self.stall = 0
        if data:
            if seq == self.rcv:
                self.recv += data
                self.rcv += len(data)
                self.unacked += 1
                if self.rst_at is not None and len(self.recv) >= self.rst_at:
                    queue.append(self.seg(0x14, self.snd_nxt))
                    self.done = self.reset = True
                    return
            if seq + len(data) != self.rcv or self.unacked >= 2:
                self.unacked = 0
                queue.append(self.seg(0x10, self.snd_nxt))
        if flags & 1 and seq + len(data) == self.rcv and not self.done:
            self.done = True
            self.rcv += 1
            queue.append(self.seg(0x11, self.snd_nxt))
        if self.until and self.until in self.recv:
            self.done = True
            self.unacked = 0
            queue.append(self.seg(0x10, self.snd_nxt))

    # response accessors
    @property
    def status(self):
        line = bytes(self.recv).split(b'\r\n')[0]
        return int(line.split()[1]) if line.startswith(b'HTTP/') else 0

    @property
    def head(self):
        return bytes(self.recv).partition(b'\r\n\r\n')[0]

    @property
    def body(self):
        return bytes(self.recv).partition(b'\r\n\r\n')[2]

    def complete(self):
        m = re.search(rb'Content-Length: (\d+)', self.head)
        return self.done and not self.reset and (m is None or len(self.body) == int(m[1]))

    def json(self):
        return json.loads(self.body)


class PC:
    """The far end of the cable; a generator script drives the connections."""

    def __init__(self, machine, script):
        self.m = machine
        self.queue = [arp_request()]
        self.conns = {}
        self.rx_idx, self.seen, self.idle, self.polls = 3, 0, 0, 0
        self.arp_ok = False
        self.dhcp_reply = None
        self.warp = 0.0
        self.script = script
        self.waiting = None                 # predicate for the current step
        self.finished = False
        self.last_advance = 0
        self.t0 = time.time()

    def on_poll(self, uc, addr, size, _):
        """Called at each net_poll_direct()."""
        m = self.m
        self.idle += 1
        self.polls += 1
        for frame in m.wire[self.seen:]:
            self.receive(frame)
            self.idle = 0
        self.seen = len(m.wire)
        if self.warp > 0 and self.polls % 50 == 0:       # let time pass
            step = min(self.warp, 20.0)
            self.warp -= step
            m.clock = (m.clock + int(step * 160_000_000)) & 0xFFFFFFFF
        if not self.queue:
            for c in self.conns.values():
                c.pump(self.queue)
        if self.idle > 100 and not self.queue:           # delayed-ACK timer
            self.idle = 0
            for c in self.conns.values():
                if c.unacked and not c.done:
                    c.unacked = 0
                    self.queue.append(c.seg(0x10, c.snd_nxt))
                if c.snd_una < c.snd_nxt and not c.done:  # retransmit
                    c.stall += 1
                    if c.stall > 40:
                        c.stall, c.snd_nxt = 0, c.snd_una
        d = RXD + self.rx_idx * 32
        if self.queue and m.r8(d + 20, 1)[0] & 0xF0 != 0xB0:
            self.deliver(d, self.queue.pop(0))
        if self.waiting is None or self.waiting():
            self.advance()
        elif self.polls - self.last_advance > 400_000:
            check('script stalled', False)
            for c in list(self.conns.values())[-6:]:
                print(f'  conn {c.sport}->{c.dport} done={c.done} reset={c.reset} rcv={len(c.recv)} '
                      f'snd={c.snd_una}/{c.snd_nxt}/{len(c.data)} win={c.win}', bytes(c.recv[:200]))
            self.finished = True
        if self.finished:
            uc.emu_stop()

    def deliver(self, d, frame):
        m = self.m
        station = m.r8(0xAF002846, 2) + m.r8(0xAF002840, 4)
        if not frame[0] & 1 and frame[:6] != station:
            return                                       # the MAC drops it
        buf = RXB + self.rx_idx * 1600
        m.w8(buf, frame + b'\0' * 4)                     # FCS
        m.w32(d + 4, buf)
        m.w8(d + 10, struct.pack('>H', len(frame) + 4))
        m.w8(d + 20, b'\xb0')
        self.rx_idx = (self.rx_idx + 1) % 40

    def advance(self):
        self.last_advance = self.polls
        try:
            step = next(self.script)
        except StopIteration:
            self.finished = True
            return
        if callable(step):
            self.waiting = step
            return
        conns = step if isinstance(step, list) else [step]
        for c in conns:
            self.conns[c.sport] = c
            self.queue.append(c.syn())
        self.waiting = lambda: all(c.done for c in conns) and not self.queue

    def receive(self, f):
        if f[12:14] == b'\x08\x06':
            if f[20:22] == b'\0\x02' and f[22:28] == DUT_MAC:
                self.arp_ok = True
            return
        ip = f[14:]
        total = struct.unpack('>H', ip[2:4])[0]
        assert csum(ip[:20]) == 0, 'bad IP checksum from payload'
        if ip[9] == 17:
            udp = ip[20:total]
            if struct.unpack('>H', udp[2:4])[0] == 68:
                self.dhcp_reply = udp[8:]
            return
        tcp = ip[20:total]
        assert csum(ip[12:20] + struct.pack('>BBH', 0, 6, len(tcp)) + tcp) == 0, 'bad TCP checksum'
        _, dport, seq, ack, off, flags, wnd = struct.unpack('>HHIIBBH', tcp[:16])
        c = self.conns.get(dport)
        if c is None:
            return
        if c.done and flags & 1:                         # our FIN-ACK was lost
            self.queue.append(c.seg(0x10, c.snd_nxt))
            return
        if not c.done:
            c.receive(seq, ack, flags, wnd, tcp[(off >> 4) * 4:], self.queue)


# ---------------------------------------------------------------- script -----
RESULTS = []


T0 = time.time()


def check(name, cond, extra=''):
    RESULTS.append(bool(cond))
    print(f"{'ok  ' if cond else 'FAIL'} [{time.time() - T0:5.0f}s] {name} {extra}".rstrip(), flush=True)


def squashfs(n):
    """minimal squashfs 4.0 superblock + filler"""
    sb = bytearray(96)
    sb[:4] = b'hsqs'
    struct.pack_into('<HH', sb, 28, 4, 0)
    struct.pack_into('<Q', sb, 40, n - 100)
    body = hashlib.shake_128(b'fs0').digest(n - 96)
    return bytes(sb) + body


def upload(key, image, pin=None, filename='image.bin', **kw):
    fields = [(key, image, filename)]
    if pin:
        fields.insert(0, ('pin', pin.encode(), None))
    return Conn(http('POST', '/upload', fields=fields), **kw)


def result(reboot=False):
    return Conn(http('POST', '/result',
                     fields=[('auto_reboot', b'true' if reboot else b'false', None)]))


def env_set(name, value):
    return Conn(http('POST', '/env/set', fields=[('name', name.encode(), None),
                                                 ('value', value.encode(), None)]))


def script(m, pc):
    u7 = m.u7
    yield lambda: pc.arp_ok
    check('ARP reply', pc.arp_ok)

    pc.queue.append(dhcp_discover())
    yield lambda: pc.dhcp_reply is not None
    r = pc.dhcp_reply
    check('DHCP offer', r and r[0] == 2 and r[16:20][:3] == DUT_IP[:3] and b'\x35\x01\x02' in r[236:],
          'yiaddr=' + '.'.join(map(str, r[16:20])))

    # parallel page load + env backup, like a browser
    pages = {'/': 'index.html', '/style.css': 'style.css', '/main.js': 'main.js',
             '/sysinfo': None}
    cs = [Conn(http('GET', p)) for p in pages]
    bk = Conn(http('POST', '/backup', fields=[('mode', b'full', None), ('target', b'smem:env', None)]))
    yield cs + [bk]
    for c, (path, fname) in zip(cs, pages.items()):
        good = c.complete() and c.status == 200
        if fname:
            data = c.body
            if b'Content-Encoding: gzip' in c.head:
                import gzip
                data = gzip.decompress(data)
            good = good and data == (FSDATA / fname).read_bytes()
        check(f'GET {path}', good, f'{c.status} {len(c.body)}B')
    check('backup smem:env', bk.complete() and bk.body == u7[0xF80000:0xFC0000], f'{len(bk.body)}B')
    info = cs[-1].json()
    parts = {p['name']: (p['start'], p['size']) for p in info['partitions']['smem']['parts']}
    check('sysinfo partitions', parts.get('reserved0') == (0xD80000, 0x180000)
          and parts.get('fs1') == (0x1000000, 0xC00000) and parts.get('cs') == (0xFF0000, 0x10000))

    rng = Conn(http('POST', '/backup', fields=[('mode', b'range', None), ('target', b'smem:fs1', None),
                                               ('start', b'0x10', None), ('size', b'0x1000', None)]))
    raw = Conn(http('POST', '/backup', fields=[('mode', b'range', None), ('target', b'raw:spi', None),
                                               ('start', b'0xC00000', None), ('size', b'4096', None)]))
    bad = Conn(http('POST', '/backup', fields=[('mode', b'range', None), ('target', b'raw:spi', None),
                                               ('start', b'0xFFFFF0', None), ('size', b'0xFFFFFFFF', None)]))
    yield [rng, raw, bad]
    check('backup range fs1 (chip1)', rng.body == m.flash[0x1000010:0x1001010])
    check('backup raw:spi range', raw.body == u7[0xC00000:0xC01000])
    check('backup bad range -> 400', bad.status == 400, str(bad.status))

    # env list, repeated (the old bump heap failed from the 6th on)
    want = m.env()
    oks = 0
    for i in range(10):
        c = Conn(http('GET', '/env/list'))
        yield c
        got = dict(line.split('=', 1) for line in c.body.decode('latin1').splitlines() if '=' in line)
        oks += c.complete() and c.status == 200 and got == want
    check('env/list x10 equals vendor env', oks == 10, f'{oks}/10, {len(want)} vars')

    # writes are locked until /unlock
    c = env_set('emu_test', 'x')
    yield c
    check('env/set locked -> 403', c.status == 403 and 'emu_test' not in m.env() and m.saves == 0)
    up = upload('uboot', u7[0xC00000:0xC40000])
    yield up
    check('upload locked -> fail', up.status == 200 and up.json()['info']['type'] == 'locked')

    pin = re.search(r'write-gate PIN: (\d+)', m.text())[1]
    wrong = str((int(pin) - 999) % 9000 + 1000)
    c1 = Conn(http('GET', f'/unlock?pin={wrong}'))
    c2 = Conn(http('GET', '/unlock'))
    yield [c1, c2]
    check('unlock wrong PIN -> 403, form page', c1.status == 403 and c2.status == 200
          and b'name=pin' in c2.body)
    c = Conn(http('GET', f'/unlock?pin={pin}'))
    yield c
    check('unlock right PIN', c.status == 200 and b'firmware.html' in c.body)

    # env writes through the vendor's own setenv code
    value = 'run a; run b;  echo two  spaces ' + 'v' * 600
    c = env_set('emu_long', value)
    yield c
    check('env/set long value', c.body == b'ok' and m.env().get('emu_long') == value
          and m.saved_env().get('emu_long') == value, f'{c.status} {c.body[:40]!r}')
    c = env_set('baudrate', '9600')
    yield c
    check('env/set baudrate refused', c.status == 500 and m.env()['baudrate'] == want['baudrate'])
    c = env_set('a b', '1')
    yield c
    check('env/set bad name -> 400', c.status == 400)
    old_ipaddr = want['ipaddr']
    c = env_set('ipaddr', '10.0.0.9')
    yield c
    c2 = Conn(http('POST', '/env/unset', fields=[('name', b'emu_long', None)]))
    yield c2
    env_now = m.env()
    check('env/unset', c2.body == b'ok' and 'emu_long' not in env_now and env_now['ipaddr'] == '10.0.0.9'
          and 'emu_long' not in m.saved_env())
    rs = Conn(http('POST', '/env/restore', fields=[('envfile', u7[0xF80000:0xFC0000], 'env.bin')]))
    yield rs
    check('env/restore from partition backup', rs.body == b'ok' and m.env()['ipaddr'] == old_ipaddr
          and m.saved_env()['ipaddr'] == old_ipaddr, f'{rs.status} {rs.body[:80]!r}')
    bad_env = bytearray(u7[0xF80000:0xFC0000])
    bad_env[100] ^= 1
    bad_env[0x20000 + 100] ^= 1
    saves = m.saves
    rs = Conn(http('POST', '/env/restore', fields=[('envfile', bytes(bad_env), 'env.bin')]))
    yield rs
    check('env/restore bad CRC -> 400', rs.status == 400 and m.saves == saves)
    c = Conn(http('POST', '/env/reset/all'))
    yield c
    check('env/reset/all refused', c.status == 500 and m.saves == saves and m.env() == want)

    # two-step upload of the bootloader, with headers split over two segments
    img = bytearray(u7[0xC00000:0xC40000])
    img[0x3FFF0:0x3FFF4] = b'EMU!'
    before = bytes(m.flash)
    up = upload('uboot', bytes(img), split=60)
    yield up
    j = up.json()
    check('upload uboot (split headers) validated, not written',
          j['status'] == 'success' and j['info']['md5'] == hashlib.md5(img).hexdigest()
          and bytes(m.flash) == before, str(j)[:120])
    n = len(m.sf_log)
    res = result()
    yield res
    j = res.json()
    ops = [o[0] for o in m.sf_log[n:]]
    check('result uboot written + verified', j['status'] == 'success'
          and m.flash[0xC00000:0xC40000] == img and ops.count('erase') == 1
          and bytes(m.flash[:0xC00000]) == before[:0xC00000]
          and bytes(m.flash[0xC40000:]) == before[0xC40000:], str(j)[:160])
    res = result()
    yield res
    check('result without new upload -> fail', res.json()['info']['type'] == 'no_upload')

    fs = squashfs(0x50000 + 123)
    up = upload('firmware', fs, filename='root "x".squashfs')
    yield up
    check('upload firmware validated', up.json()['status'] == 'success', str(up.json())[:120])
    res = result()
    yield res
    j = res.json()
    check('result fs0 written, tail erased', j['status'] == 'success'
          and m.flash[:len(fs)] == fs and m.flash[len(fs):0xC00000] == b'\xff' * (0xC00000 - len(fs))
          and bytes(m.flash[0xC00000:0xF80000]) == bytes(img) + before[0xC40000:0xF80000], str(j)[:160])
    n = len(m.sf_log)
    up = upload('firmware', fs)
    yield up
    res = result()
    yield res
    j = res.json()
    check('same image again: no erase', j['status'] == 'success'
          and not [o for o in m.sf_log[n:] if o[0] in ('erase', 'write')], str(j)[:160])

    cases = [('jffs2', b'\x85\x19' + bytes(8192), 'little-endian jffs2'),
             ('env', bytes(bad_env), 'env bad CRC'),
             ('uboot', bytes(0x10000), 'uboot garbage'),
             ('firmware', fs[:0x20000], 'truncated squashfs'),
             ('uboot', bytes(img) + b'x', 'uboot too big')]
    for key, data, label in cases:
        up = upload(key, data)
        yield up
        j = up.json()
        check(f'upload rejected: {label}', j['status'] == 'fail'
              and j['info']['type'] in ('wrong_file_type', 'file_too_big'), str(j)[:140])
    res = result()
    yield res
    check('nothing pending after rejects', res.json()['status'] == 'fail')

    # robustness
    c1 = Conn(http('POST', '/env/set', raw_body=b'name=x', ctype=None))
    c2 = Conn(http('GET', '/nope'))
    c3 = Conn(http('GET', '/main.js'), rst_at=3000)
    yield [c1, c2, c3]
    check('POST without Content-Type survives', c1.status == 400, str(c1.status))
    check('unknown URL -> 404', c2.status == 404, str(c2.status))
    huge = Conn(http('POST', '/upload', length=0xFFFFFFFF, raw_body=bytes(9000),
                     ctype='multipart/form-data; boundary=b'), stall_at=9100)
    pc.conns[huge.sport] = huge
    pc.queue.append(huge.syn())
    yield lambda: huge.snd_una >= 9000
    pc.warp = 75.0
    yield lambda: huge.reset
    check('absurd Content-Length: no crash, idle reset', huge.reset)

    big = Conn(http('POST', '/upload', fields=[('firmware', bytes(0x200000), 'x.bin')]),
               stall_at=4000)
    pc.conns[big.sport] = big
    pc.queue.append(big.syn())
    yield lambda: big.snd_una >= 4000
    big2 = upload('firmware', fs)
    yield big2
    check('second upload during a stalled one -> 503', big2.status == 503, str(big2.status))
    pc.warp = 75.0
    yield lambda: big.reset
    check('stalled upload reset after idle timeout', big.reset)
    up = upload('firmware', fs)
    yield up
    check('upload works again', up.status == 200 and up.json()['status'] == 'success')
    c = Conn(http('POST', '/webterm/exec', fields=[('cmd', b'__CANCEL_REPEAT__', None)]))
    c2 = Conn(http('POST', '/webterm/exec', fields=[('cmd', b'get ipaddr', None)]))
    yield [c, c2]
    check('webterm empty output closes', c.done and c.status == 200)
    check('webterm get ipaddr', f'ipaddr={old_ipaddr}'.encode() in c2.body, repr(c2.body[-40:]))

    tn = Conn(b'', port=23, keep=True)
    tn.until = b'IPQ# '
    yield tn
    tn.done, tn.data, tn.until = False, b'printenv\r\n', b'vars, vendor RAM env)'
    yield lambda: tn.done
    check('telnet printenv', b'ipaddr=' + old_ipaddr.encode() in tn.recv, f'{len(tn.recv)}B')
    queue_rst = tn.seg(0x14, tn.snd_nxt)
    pc.queue.append(queue_rst)

    up = upload('firmware', fs)
    yield up
    res = result(reboot=True)
    yield res
    check('result auto_reboot: answered', res.json()['info']['reboot'] is True)
    yield lambda: False                                  # until the reset


def main():
    elf = sys.argv[1] if len(sys.argv) > 1 else ROOT / 'openwrt-port/uboot-payload/build/ubkk.elf'
    m = Machine(elf)
    pc = PC(m, None)
    pc.script = script(m, pc)
    m.uc.hook_add(UC_HOOK_MEM_WRITE, m.mmio, None, 0x0F002080, 0x0F0020A0)
    m.hook(m.sym['net_poll_direct'], pc.on_poll)
    entry = m.sym['ubkk_main']
    for reg, value in ((UC_MIPS_REG_SP, 0x9DBE0000), (UC_MIPS_REG_GP, VEND_GP),
                       (UC_MIPS_REG_K0, GD),
                       (UC_MIPS_REG_A0, 1), (UC_MIPS_REG_A1, 0),
                       (UC_MIPS_REG_RA, STOP), (UC_MIPS_REG_T9, entry)):
        m.uc.reg_write(reg, value)
    trace = []
    if os.environ.get('EMU_TRACE'):
        from unicorn import UC_HOOK_BLOCK
        def blk(uc, addr, size, _):
            trace.append(addr)
            del trace[:-200]
        m.uc.hook_add(UC_HOOK_BLOCK, blk)
    fault = None
    try:
        m.uc.emu_start(entry, STOP, timeout=int(os.environ.get('EMU_TIMEOUT', '900')) * 1_000_000)
    except UcError as e:
        fault = e
    except AssertionError as e:
        fault = e
    check('auto reboot issued after response', m.reset_seen)
    if trace:
        names = sorted((v, k) for k, v in m.sym.items())
        def sym(a):
            best = [(v, k) for v, k in names if v <= a]
            return f'{best[-1][1]}+{a - best[-1][0]:#x}' if best and a >= 0x9E000000 else ''
        print('last blocks:', ' '.join(f'{a:#x}({sym(a)})' for a in trace[-40:]))

    if os.environ.get('EMU_CONSOLE'):
        Path(os.environ['EMU_CONSOLE']).write_text(m.text())
    if fault or not pc.finished and not m.reset_seen or not all(RESULTS):
        print(m.text()[-4000:])
    bad = re.findall(r'.*(?:heap corrupted|bad free|not consumed).*', m.text())
    check('console: no heap/TX errors', not bad, '; '.join(bad[:3]))
    print(f'--- frames on wire: {len(m.wire)}, CPU fault: {fault}, '
          f'PC=0x{m.uc.reg_read(UC_MIPS_REG_PC):08x}, {time.time() - pc.t0:.0f}s')
    ok = not fault and m.reset_seen and RESULTS and all(RESULTS)
    print(f'{sum(RESULTS)}/{len(RESULTS)} checks passed')
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
