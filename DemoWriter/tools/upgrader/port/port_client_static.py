"""Statically port the client.dll anchors of the native toolchain from one client build to another.

    python tools/upgrader/port/port_client_static.py \
        --old-client  reports/build-transition-14188-20261001/inputs/client_9ddf30d68b8ef666.dll \
        --new-client  reports/build-transition-2000924-20261002/inputs/client_d7db25d48f1d10c5.dll \
        --engine2     reports/build-transition-2000924-20261002/inputs/engine2_d51f38d013adc2e9.dll \
        --manifest    reports/build-transition-2000924-20261002/installed-build-manifest.json \
        --out-dir     reports/build-transition-2000924-20261002/client-static

Read-only on every input. Never loads a DLL, never opens a process, never launches the game.

Methods (the same ones that produced the 2000922 proofs, applied old->new):
  * schema: class records parsed from client.dll schema registration data (qualify_reader_anchors.py layout:
    name ptr +8, size u32 +32, field count u16 +36, field array +48; field record 32 bytes, name +0, offset u32 +16).
    Every schema class with fields is enumerated in both images, not only the 17 reader classes.
  * code: masked-byte signatures (direct call/jump displacements and RIP displacements wildcarded,
    scan_static.find_sig), restricted to .pdata function starts, then whole-fragment and bounded-CFG masked
    equality (compare_cfg_clock.serialize). An instruction inside a function is mapped by exact instruction
    ordinal only when every masked instruction from the fragment start up to it is identical.
    Non-unique signatures fall back to caller and vtable-slot cross references; disagreement fails closed.
  * RIP globals (clock slot, entity-system globals, other .data/.rdata slots): every exact RIP reference in the
    old .text is a vote; each ported referencing instruction gives the new target. All votes must agree.
  * RTTI objects (vtables, complete-object locators, type descriptors): by mangled type name + locator offsets.
Any non-unique or disagreeing result is AMBIGUOUS, any absent result is MISSING; neither is ever guessed.
"""
import argparse
import bisect
import datetime as dt
import functools
import hashlib
import json
import os
import re
import struct
import sys
from pathlib import Path

import numpy as np
import pefile
from capstone import Cs, CS_ARCH_X86, CS_MODE_64, CS_GRP_CALL, CS_GRP_JUMP, CS_GRP_RET
from capstone.x86 import X86_OP_IMM, X86_OP_MEM, X86_OP_REG, X86_REG_RIP

ROOT = Path(__file__).resolve().parents[3]
SCRIPT_SHA = None
MAX_CFG_BYTES = 0x2000
MAX_CFG_INSTRUCTIONS = 2000
MAX_VOTES = 24

md = Cs(CS_ARCH_X86, CS_MODE_64)
md.detail = True


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest().upper()


class Fail(Exception):
    pass


def require(ok, message):
    if not ok:
        raise Fail(message)


# ----------------------------------------------------------------------------------------------------------------
# PE image
# ----------------------------------------------------------------------------------------------------------------
class Image:
    def __init__(self, path, expected_sha=None):
        self.path = Path(path)
        self.blob = self.path.read_bytes()
        self.sha256 = hashlib.sha256(self.blob).hexdigest().upper()
        if expected_sha:
            require(self.sha256 == expected_sha.upper(), f'{path}: sha {self.sha256} != pinned {expected_sha}')
        self.pe = pefile.PE(data=self.blob, fast_load=True)
        self.base = self.pe.OPTIONAL_HEADER.ImageBase
        self.size = self.pe.OPTIONAL_HEADER.SizeOfImage
        self.sections = []
        for s in self.pe.sections:
            self.sections.append({'name': s.Name.rstrip(b'\0').decode(), 'va': s.VirtualAddress, 'vsize': s.Misc_VirtualSize,
                                  'raw': s.PointerToRawData, 'rsize': s.SizeOfRawData, 'flags': s.Characteristics})
        self.text = next(s for s in self.sections if s['name'] == '.text')
        d = self.pe.OPTIONAL_HEADER.DATA_DIRECTORY[3]
        raw = self.read(d.VirtualAddress, d.Size)
        arr = np.frombuffer(raw[:len(raw) // 12 * 12], dtype='<u4').reshape(-1, 3)
        order = np.argsort(arr[:, 0], kind='stable')
        self.pd_start = arr[order, 0].astype(np.int64)
        self.pd_end = arr[order, 1].astype(np.int64)
        self.pd_unwind = arr[order, 2].astype(np.int64)
        self.pd_start_set = set(int(x) for x in self.pd_start)
        self._text_arrays = None

    # address helpers
    def section_of(self, rva):
        for s in self.sections:
            if s['va'] <= rva < s['va'] + max(s['vsize'], s['rsize']):
                return s
        return None

    def section_name(self, rva):
        s = self.section_of(rva)
        return s['name'] if s else None

    def off(self, rva):
        s = self.section_of(rva)
        if s is None or rva - s['va'] >= s['rsize']:
            return None
        return s['raw'] + rva - s['va']

    def rva_of_off(self, off):
        for s in self.sections:
            if s['raw'] <= off < s['raw'] + s['rsize']:
                return s['va'] + off - s['raw']
        return None

    def read(self, rva, n):
        o = self.off(rva)
        require(o is not None, f'rva {rva:#x} has no file bytes')
        data = self.blob[o:o + n]
        require(len(data) == n, f'short read at {rva:#x}')
        return data

    def u32(self, rva):
        return struct.unpack('<I', self.read(rva, 4))[0]

    def u64(self, rva):
        return struct.unpack('<Q', self.read(rva, 8))[0]

    def cstr(self, rva, limit=512):
        o = self.off(rva)
        if o is None:
            return None
        end = self.blob.find(b'\0', o, o + limit)
        if end < 0:
            return None
        try:
            return self.blob[o:end].decode('ascii')
        except UnicodeDecodeError:
            return None

    def is_text(self, rva):
        return self.text['va'] <= rva < self.text['va'] + self.text['vsize']

    # .pdata
    def fragment(self, rva):
        i = int(np.searchsorted(self.pd_start, rva, side='right')) - 1
        if i >= 0 and self.pd_start[i] <= rva < self.pd_end[i]:
            return int(self.pd_start[i]), int(self.pd_end[i]), int(self.pd_unwind[i])
        return None

    def primary(self, start):
        """Follow UNW_FLAG_CHAININFO to the primary function entry (bounded)."""
        seen = 0
        frag = self.fragment(start)
        while frag and seen < 16:
            s, e, u = frag
            hdr = self.read(u, 4)
            flags = hdr[0] >> 3
            if not flags & 4:
                return s
            count = hdr[2]
            chained = u + 4 + ((count + 1) & ~1) * 2
            cs, ce, cu = struct.unpack('<III', self.read(chained, 12))
            frag = (cs, ce, cu)
            seen += 1
        return frag[0] if frag else start

    # instruction helpers
    def decode(self, rva):
        got = list(md.disasm(self.read(rva, 16), self.base + rva, count=1))
        return got[0] if got else None

    def linear(self, start, end):
        out = []
        at = start
        data = self.read(start, end - start)
        for ins in md.disasm(data, self.base + start):
            out.append(ins)
        return out

    def text_arrays(self):
        if self._text_arrays is None:
            t = self.text
            raw = np.frombuffer(self.blob, dtype=np.uint8, count=t['rsize'], offset=t['raw'])
            self._text_arrays = raw
        return self._text_arrays


def norm(img, ins):
    """Masked bytes: direct call/jump displacement and RIP displacement zeroed (compare_cfg_clock.serialize)."""
    raw = bytearray(ins.bytes)
    if (ins.group(CS_GRP_CALL) or ins.group(CS_GRP_JUMP)) and ins.imm_size:
        for n in range(ins.imm_offset, ins.imm_offset + ins.imm_size):
            raw[n] = 0
    if any(o.type == X86_OP_MEM and o.mem.base == X86_REG_RIP for o in ins.operands) and ins.disp_size:
        for n in range(ins.disp_offset, ins.disp_offset + ins.disp_size):
            raw[n] = 0
    return bytes(raw)


def mask_of(ins):
    m = [False] * ins.size
    if (ins.group(CS_GRP_CALL) or ins.group(CS_GRP_JUMP)) and ins.imm_size:
        for n in range(ins.imm_offset, ins.imm_offset + ins.imm_size):
            m[n] = True
    if any(o.type == X86_OP_MEM and o.mem.base == X86_REG_RIP for o in ins.operands) and ins.disp_size:
        for n in range(ins.disp_offset, ins.disp_offset + ins.disp_size):
            m[n] = True
    return m


def rip_targets(img, ins):
    return [ins.address + ins.size + o.mem.disp - img.base for o in ins.operands if o.type == X86_OP_MEM and o.mem.base == X86_REG_RIP]


def branch_target(img, ins):
    if (ins.group(CS_GRP_CALL) or ins.group(CS_GRP_JUMP)) and ins.operands and ins.operands[0].type == X86_OP_IMM:
        return ins.operands[0].imm - img.base
    return None


def row(img, ins):
    obj = {'rva': hex(ins.address - img.base), 'bytes': ins.bytes.hex(), 'mnemonic': ins.mnemonic, 'operands': ins.op_str}
    t = branch_target(img, ins)
    if t is not None:
        obj['target_rva'] = hex(t)
    r = rip_targets(img, ins)
    if r:
        obj['rip_rvas'] = [hex(x) for x in r]
    return obj


def cfg(img, entry):
    """Bounded direct control flow from entry (compare_cfg_clock.cfg, unchanged limits)."""
    todo = [entry]
    seen = {}
    external = []
    while todo:
        at = todo.pop()
        while at not in seen:
            if not entry <= at < entry + MAX_CFG_BYTES:
                external.append(hex(at))
                break
            i = img.decode(at)
            require(i is not None, f'decode failed at {at:#x}')
            seen[at] = i
            require(len(seen) <= MAX_CFG_INSTRUCTIONS, f'instruction bound at {entry:#x}')
            if i.group(CS_GRP_RET):
                break
            if i.group(CS_GRP_JUMP):
                target = i.operands[0].imm - img.base if i.operands and i.operands[0].type == X86_OP_IMM else None
                if target is None:
                    external.append('indirect@' + hex(at))
                    break
                if entry <= target < entry + MAX_CFG_BYTES:
                    todo.append(target)
                else:
                    external.append(hex(target))
                if i.mnemonic in ('jmp', 'ljmp'):
                    break
            at += i.size
    return [seen[x] for x in sorted(seen)], sorted(set(external))


def serialize(img, entry):
    items, external = cfg(img, entry)
    return {'entry_rva': hex(entry), 'instructions': [row(img, i) for i in items], 'instruction_count': len(items),
            'external_jumps': external, 'normalized_bytes': [norm(img, i).hex() for i in items]}


def leaf_end(img, rva, limit=0x400):
    """End of straight-line code from rva: after the first ret, unconditional jmp or int3 (bounded)."""
    end = rva
    for ins in img.linear(rva, rva + limit):
        end = ins.address - img.base + ins.size
        if ins.group(CS_GRP_RET) or ins.mnemonic in ('jmp', 'int3'):
            break
    return end


# ----------------------------------------------------------------------------------------------------------------
# Porter
# ----------------------------------------------------------------------------------------------------------------
class Porter:
    def __init__(self, old, new):
        self.old, self.new = old, new
        self.cache = {}
        self._new_text = new.blob[new.text['raw']:new.text['raw'] + new.text['rsize']]

    # ---- signatures ------------------------------------------------------------------------------------------
    def fragment_or_leaf(self, img, rva):
        frag = img.fragment(rva)
        if frag:
            return frag[0], frag[1], True
        return rva, leaf_end(img, rva), False   # leaf code without unwind data: start at the anchor itself

    def signature(self, start, end, limit):
        raw = bytearray()
        mask = []
        for ins in self.old.linear(start, min(end, start + 0x4000)):
            if limit and len(raw) >= limit:
                break
            raw += ins.bytes
            mask += mask_of(ins)
        return bytes(raw), mask

    def sig_hits(self, raw, mask, pdata_only):
        expr = b''.join(b'.' if w else re.escape(bytes([b])) for b, w in zip(raw, mask))
        hits = []
        for m in re.finditer(expr, self._new_text, re.DOTALL):
            rva = self.new.text['va'] + m.start()
            if pdata_only and rva not in self.new.pd_start_set:
                continue
            hits.append(rva)
            if len(hits) > 64:
                break
        return hits

    def find_function(self, start, end, is_pdata):
        attempts = []
        for limit in (None, 128, 64, 32):
            raw, mask = self.signature(start, end, limit)
            if limit is None and len(raw) > 0x1000:
                continue
            hits = self.sig_hits(raw, mask, pdata_only=is_pdata)
            attempts.append({'prefix_bytes': len(raw), 'pdata_starts_only': is_pdata, 'hit_count': len(hits),
                             'hits': [hex(h) for h in hits[:16]]})
            if len(hits) == 1:
                return hits[0], attempts, 'masked_signature'
            if len(hits) > 1:
                return None, attempts, 'masked_signature_nonunique'
        return None, attempts, 'masked_signature_absent'

    # ---- cross references (fallback) ------------------------------------------------------------------------
    def old_branch_refs(self, target, limit=MAX_VOTES):
        """Direct E8/E9 rel32 references in old .text."""
        t = self.old.text
        raw = np.frombuffer(self.old.blob, dtype=np.uint8, count=t['rsize'], offset=t['raw'])
        out = []
        for op in (0xE8, 0xE9):
            pos = np.nonzero(raw[:-5] == op)[0]
            disp = (raw[pos + 1].astype(np.int64) | (raw[pos + 2].astype(np.int64) << 8) |
                    (raw[pos + 3].astype(np.int64) << 16) | (raw[pos + 4].astype(np.int64) << 24))
            disp = np.where(disp >= 2 ** 31, disp - 2 ** 32, disp)
            dest = t['va'] + pos + 5 + disp
            for p in pos[dest == target][:limit]:
                out.append(int(t['va'] + p))
        return out[:limit]

    def old_abs_refs(self, target):
        pat = struct.pack('<Q', self.old.base + target)
        out = []
        for m in re.finditer(re.escape(pat), self.old.blob):
            r = self.old.rva_of_off(m.start())
            if r is not None and not self.old.is_text(r):
                out.append(r)
        return out

    def old_rip_refs(self, target, limit=None):
        """Every instruction in old .text whose RIP-relative operand resolves exactly to target."""
        key = ('riprefs', target)
        if key in self.cache:
            refs = self.cache[key]
            return refs if limit is None else refs[:limit]
        t = self.old.text
        if getattr(self, '_rip_base', None) is None:
            raw = np.frombuffer(self.old.blob, dtype=np.uint8, count=t['rsize'], offset=t['raw'])
            n = len(raw) - 8
            d = (raw[:n].astype(np.int64) | (raw[1:n + 1].astype(np.int64) << 8) |
                 (raw[2:n + 2].astype(np.int64) << 16) | (raw[3:n + 3].astype(np.int64) << 24))
            d -= (d >= 2 ** 31) * (2 ** 32)
            d += t['va'] + 4 + np.arange(n, dtype=np.int64)
            self._rip_base = d          # disp position p -> p + 4 + disp32(p)
        refs = []
        for tail in (0, 1, 2, 4):
            cand = np.nonzero(self._rip_base == target - tail)[0]
            for c in cand:
                disp_rva = int(t['va'] + c)
                frag = self.old.fragment(disp_rva)
                if not frag:
                    continue
                bounds = self._boundaries(self.old, frag[0], frag[1])
                for back in range(1, 12):
                    start = disp_rva - back
                    # only an instruction boundary of a linear sweep from the .pdata fragment start counts
                    if start not in bounds:
                        continue
                    ins = self.old.decode(start)
                    if ins is None or ins.disp_offset != back or ins.size != back + 4 + tail:
                        continue
                    if target in rip_targets(self.old, ins):
                        refs.append(start)
                        break
        good = sorted(set(refs))
        self.cache[key] = good
        return good if limit is None else good[:limit]

    @functools.lru_cache(maxsize=None)
    def _boundaries_cached(self, which, start, end):
        img = self.old if which == 'old' else self.new
        return frozenset(i.address - img.base for i in img.linear(start, end))

    def _boundaries(self, img, start, end):
        return self._boundaries_cached('old' if img is self.old else 'new', start, end)

    # ---- function / instruction port ------------------------------------------------------------------------
    def port_fragment(self, start, end, is_pdata, allow_xref=2):
        key = ('frag', start, allow_xref)
        if key in self.cache:
            return self.cache[key]
        hit, attempts, method = self.find_function(start, end, is_pdata)
        result = {'old_fragment': hex(start), 'signature_attempts': attempts}
        if hit is None and allow_xref > 0:
            votes = {}
            evidence = []
            for ref in self.old_branch_refs(start, limit=12):
                p = self.port_instruction(ref, allow_xref=allow_xref - 1)
                if p.get('new') is None:
                    continue
                ins = self.new.decode(p['new'])
                t = branch_target(self.new, ins) if ins else None
                if t is not None:
                    votes.setdefault(t, []).append(hex(ref))
                    evidence.append({'old_branch': hex(ref), 'new_branch': hex(p['new']), 'new_target': hex(t)})
            for ref in self.old_rip_refs(start)[:12]:
                p = self.port_instruction(ref, allow_xref=allow_xref - 1)
                if p.get('new') is None:
                    continue
                ts = rip_targets(self.new, self.new.decode(p['new']))
                if len(ts) == 1:
                    votes.setdefault(ts[0], []).append('rip@' + hex(ref))
                    evidence.append({'old_rip_ref': hex(ref), 'new_rip_ref': hex(p['new']), 'new_target': hex(ts[0])})
            for ref in self.old_abs_refs(start)[:12]:
                v = self.port_rtti_slot(ref)
                if v is not None:
                    votes.setdefault(v, []).append('vtable@' + hex(ref))
                    evidence.append({'old_pointer_slot': hex(ref), 'new_target': hex(v)})
            result['xref_votes'] = {hex(k): v for k, v in votes.items()}
            result['xref_evidence'] = evidence[:24]
            if len(votes) == 1:
                hit = next(iter(votes))
                method = 'xref_votes'
            elif len(votes) > 1:
                method = 'xref_votes_disagree'
        result['method'] = method
        result['new_fragment'] = hex(hit) if hit is not None else None
        if hit is not None:
            old_ins = self.old.linear(start, end)
            nfrag = self.new.fragment(hit) if is_pdata else None
            new_end = nfrag[1] if nfrag else leaf_end(self.new, hit)
            new_ins = self.new.linear(hit, new_end)
            a = [norm(self.old, i) for i in old_ins]
            b = [norm(self.new, i) for i in new_ins]
            result['fragment_linear_masked_equal'] = a == b
            result['fragment_scope'] = 'pdata_fragment' if is_pdata else 'leaf_straight_line'
            result['old_fragment_bytes'] = end - start
            result['new_fragment_bytes'] = new_end - hit
        self.cache[key] = result
        return result

    def port_instruction(self, rva, allow_xref=2):
        key = ('ins', rva, allow_xref)
        if key in self.cache:
            return self.cache[key]
        start, end, is_pdata = self.fragment_or_leaf(self.old, rva)
        res = {'old': hex(rva), 'kind': 'code'}
        if is_pdata and rva not in self._boundaries(self.old, start, end):
            res.update(new=None, status='NOT_INSTRUCTION', reason='not an instruction boundary in its .pdata fragment')
            self.cache[key] = res
            return res
        f = self.port_fragment(start, end, is_pdata, allow_xref)
        res['fragment'] = f
        if f['new_fragment'] is None:
            res.update(new=None, status='AMBIGUOUS' if 'nonunique' in f['method'] or 'disagree' in f['method'] else 'MISSING')
            self.cache[key] = res
            return res
        nstart = int(f['new_fragment'], 16)
        old_seq = [i for i in self.old.linear(start, rva + 16) if i.address - self.old.base <= rva]
        new_seq = self.new.linear(nstart, nstart + (rva - start) + 16)[:len(old_seq)]
        ok = len(new_seq) == len(old_seq) and all(norm(self.old, a) == norm(self.new, b) for a, b in zip(old_seq, new_seq))
        if not ok:
            res.update(new=None, status='MISSING', reason='masked instruction prefix differs before the anchor')
        else:
            n = new_seq[-1].address - self.new.base
            res.update(new=n, status='SAME' if n == rva else 'MOVED', ordinal=len(old_seq) - 1,
                       old_bytes=old_seq[-1].bytes.hex(), new_bytes=new_seq[-1].bytes.hex())
        self.cache[key] = res
        return res

    # ---- RTTI -----------------------------------------------------------------------------------------------
    def col_at(self, img, rva):
        try:
            v = struct.unpack('<6I', img.read(rva, 24))
        except Fail:
            return None
        if v[0] == 1 and v[5] == rva:
            return v
        return None

    def td_name(self, img, td):
        return img.cstr(td + 16, 400)

    def rtti_kind(self, img, rva):
        """Return (kind, type_name, object_offset, cd_offset) for a vtable, locator or type descriptor rva."""
        try:
            col_ptr = img.u64(rva - 8) - img.base
            col = self.col_at(img, col_ptr)
            if col:
                return ('vtable', self.td_name(img, col[3]), col[1], col[2])
        except Fail:
            pass
        col = self.col_at(img, rva)
        if col:
            return ('locator', self.td_name(img, col[3]), col[1], col[2])
        name = img.cstr(rva + 16, 400)
        if name and name.startswith('.?A'):
            return ('type_descriptor', name, None, None)
        owners = self.hierarchy_owners(img, rva)
        if owners:
            names = sorted(set(self.td_name(img, c[3]) for c in owners))
            if len(names) == 1:
                return ('hierarchy', names[0], None, None)
        return None

    def hierarchy_owners(self, img, rva):
        """Complete-object locators whose classHierarchyDescriptor field equals rva."""
        out = []
        for m in re.finditer(re.escape(struct.pack('<I', rva)), img.blob):
            if m.start() < 16:
                continue
            c_rva = img.rva_of_off(m.start() - 16)
            if c_rva is None:
                continue
            col = self.col_at(img, c_rva)
            if col and col[4] == rva:
                out.append(col)
        return out

    def rtti_find(self, img, kind, name, offset, cd):
        key = ('rtti', id(img), kind, name, offset, cd)
        if key in self.cache:
            return self.cache[key]
        hits = [m.start() for m in re.finditer(re.escape(name.encode() + b'\0'), img.blob)]
        tds = [img.rva_of_off(h) - 16 for h in hits]
        out = []
        if kind == 'type_descriptor':
            out = tds
        elif kind == 'hierarchy':
            for td in tds:
                for m in re.finditer(re.escape(struct.pack('<I', td)), img.blob):
                    col_rva = img.rva_of_off(m.start() - 12) if m.start() >= 12 else None
                    col = self.col_at(img, col_rva) if col_rva is not None else None
                    if col and col[3] == td:
                        out.append(col[4])
        else:
            for td in tds:
                for m in re.finditer(re.escape(struct.pack('<I', td)), img.blob):
                    col_rva = img.rva_of_off(m.start() - 12) if m.start() >= 12 else None
                    if col_rva is None:
                        continue
                    col = self.col_at(img, col_rva)
                    if not col or col[1] != offset or col[2] != cd or col[3] != td:
                        continue
                    if kind == 'locator':
                        out.append(col_rva)
                    else:
                        for ref in re.finditer(re.escape(struct.pack('<Q', img.base + col_rva)), img.blob):
                            vt = img.rva_of_off(ref.start() + 8)
                            if vt is not None and img.section_name(vt) == '.rdata':
                                out.append(vt)
        out = sorted(set(out))
        self.cache[key] = out
        return out

    def port_rtti(self, rva):
        k = self.rtti_kind(self.old, rva)
        if not k:
            return None
        kind, name, offset, cd = k
        old_hits = self.rtti_find(self.old, kind, name, offset, cd)
        hits = self.rtti_find(self.new, kind, name, offset, cd)
        res = {'old': hex(rva), 'kind': 'rtti_' + kind, 'type_name': name, 'object_offset': offset,
               'old_candidates': [hex(x) for x in old_hits], 'new_candidates': [hex(x) for x in hits]}
        if len(old_hits) == 1 and len(hits) == 1:
            res.update(new=hits[0], status='SAME' if hits[0] == rva else 'MOVED')
        elif len(old_hits) > 1 or len(hits) > 1:
            res.update(new=None, status='AMBIGUOUS', reason='more than one RTTI object for this name/offset')
        else:
            res.update(new=None, status='MISSING')
        return res

    def vtable_containing(self, img, slot_rva, max_slots=1024):
        """Nearest preceding vtable start (pointer to a locator at vt-8) for a slot rva in .rdata."""
        for back in range(0, max_slots * 8, 8):
            vt = slot_rva - back
            try:
                col = self.col_at(img, img.u64(vt - 8) - img.base)
            except Fail:
                return None
            if col:
                return vt
        return None

    def port_rtti_slot(self, old_slot_rva):
        vt = self.vtable_containing(self.old, old_slot_rva)
        if vt is None:
            return None
        r = self.port_rtti(vt)
        if not r or r.get('new') is None:
            return None
        try:
            return self.new.u64(r['new'] + (old_slot_rva - vt)) - self.new.base
        except Fail:
            return None

    # ---- RIP globals ----------------------------------------------------------------------------------------
    def port_global(self, rva):
        key = ('glob', rva)
        if key in self.cache:
            return self.cache[key]
        refs = self.old_rip_refs(rva)
        res = {'old': hex(rva), 'kind': 'rip_global', 'old_exact_rip_refs': len(refs)}
        votes = {}
        evidence = []
        if refs:
            step = max(1, len(refs) // MAX_VOTES)
            for ref in refs[::step][:MAX_VOTES]:
                p = self.port_instruction(ref, allow_xref=0)
                if p.get('new') is None:
                    evidence.append({'old_ref': hex(ref), 'status': p['status']})
                    continue
                targets = rip_targets(self.new, self.new.decode(p['new']))
                require(len(targets) == 1, f'unexpected RIP operand count at new {p["new"]:#x}')
                votes.setdefault(targets[0], []).append(hex(ref))
                evidence.append({'old_ref': hex(ref), 'new_ref': hex(p['new']), 'new_target': hex(targets[0])})
        res['votes'] = {hex(k): len(v) for k, v in votes.items()}
        res['evidence'] = evidence
        if len(votes) == 1:
            n = next(iter(votes))
            res.update(new=n, status='SAME' if n == rva else 'MOVED', agreeing_votes=len(votes[n]))
        elif len(votes) > 1:
            res.update(new=None, status='AMBIGUOUS', reason='ported references disagree on the new target')
        else:
            res.update(new=None, status='MISSING', reason='no exact RIP reference could be ported' if refs else 'no exact RIP reference in old .text')
        self.cache[key] = res
        return res

    # ---- dispatcher -----------------------------------------------------------------------------------------
    def classify_old(self, rva):
        img = self.old
        sec = img.section_name(rva)
        if sec is None:
            return 'outside_image'
        if sec == '.text':
            frag = img.fragment(rva)
            if frag is None:
                return 'text_no_pdata'
            if rva == frag[0]:
                return 'function_entry'
            if rva in self._boundaries(img, frag[0], frag[1]):
                return 'instruction'
            return 'text_not_instruction'
        if sec in ('.rdata', '.data'):
            k = self.rtti_kind(img, rva)
            if k:
                return 'rtti_' + k[0]
            if self.old_rip_refs(rva, limit=1):
                return 'rip_global'
            if sec == '.rdata' and rva % 8 == 0:
                vt = self.vtable_containing(img, rva, max_slots=512)
                if vt is not None and vt != rva and img.is_text(img.u64(rva) - img.base):
                    return 'rtti_vtable_slot'
            return sec[1:] + '_unreferenced'
        return sec[1:]

    def port_vtable_slot(self, rva):
        vt = self.vtable_containing(self.old, rva, max_slots=512)
        r = self.port_rtti(vt)
        res = {'old': hex(rva), 'kind': 'rtti_vtable_slot', 'old_vtable': hex(vt), 'slot_byte_offset': hex(rva - vt),
               'vtable_port': r}
        if r and r.get('new') is not None:
            n = r['new'] + (rva - vt)
            ok = self.new.is_text(self.new.u64(n) - self.new.base)
            if ok:
                res.update(new=n, status='SAME' if n == rva else 'MOVED')
            else:
                res.update(new=None, status='MISSING', reason='new vtable shorter than slot offset')
        else:
            res.update(new=None, status=(r or {}).get('status', 'MISSING'))
        return res

    def port(self, rva):
        cls = self.classify_old(rva)
        if cls in ('function_entry', 'instruction', 'text_no_pdata'):
            r = dict(self.port_instruction(rva))
        elif cls == 'rtti_vtable_slot':
            r = self.port_vtable_slot(rva)
        elif cls.startswith('rtti_'):
            r = self.port_rtti(rva)
        elif cls == 'rip_global':
            r = dict(self.port_global(rva))
        else:
            r = {'old': hex(rva), 'new': None, 'status': 'UNPORTABLE', 'reason': cls}
        r['old_class'] = cls
        if r.get('new') is not None and not isinstance(r['new'], str):
            r['new_hex'] = hex(r['new'])
        return r


# ----------------------------------------------------------------------------------------------------------------
# Stage 1: schema (qualify_reader_anchors.py method) -> reader-static-anchors successor
# ----------------------------------------------------------------------------------------------------------------
READER_CLASSES = ['CPlayer_ObserverServices', 'CPlayer_CameraServices', 'CCSPlayer_CameraServices', 'C_BasePlayerPawn',
                  'CBasePlayerController', 'CCSPlayerController', 'C_CSPlayerPawnBase', 'C_CSPlayerPawn',
                  'C_BaseEntity', 'CGameSceneNode', 'CGameSceneNodeHandle', 'CSkeletonInstance', 'CModelState',
                  'CBodyComponentBaseAnimGraph', 'CBaseAnimGraphController', 'AnimGraph2SerializedPoseRecipeSlot_t',
                  'CPlayer_WeaponServices']


def schema_named(img, name):
    """Exact qualify_reader_anchors.Image.schema: name string -> pointer refs -> record = ref-8, unique required."""
    candidates = []
    for match in re.finditer(re.escape(name.encode() + b'\0'), img.blob):
        va = img.base + img.rva_of_off(match.start())
        for ref in re.finditer(re.escape(struct.pack('<Q', va)), img.blob):
            record = ref.start() - 8
            try:
                size, count = struct.unpack_from('<IH', img.blob, record + 32)
                array = struct.unpack_from('<Q', img.blob, record + 48)[0]
                if not (0 < size < 0x10000 and 0 < count < 2000 and array > img.base):
                    continue
                fields = []
                for i in range(count):
                    raw = img.read(array - img.base + i * 32, 32)
                    fname = img.cstr(struct.unpack_from('<Q', raw)[0] - img.base, 256)
                    require(fname is not None, 'field name')
                    offset = struct.unpack_from('<I', raw, 16)[0]
                    require(offset < size, 'Field outside class')
                    fields.append({'name': fname, 'offset': offset, 'hex': hex(offset),
                                   'field_record_rva': hex(array - img.base + i * 32), 'raw_record': raw.hex()})
                candidates.append({'class_record_rva': hex(img.rva_of_off(record)), 'size': size, 'field_count': count, 'fields': fields})
            except (Fail, ValueError, UnicodeError, struct.error, TypeError):
                continue
    require(len(candidates) == 1, f'Nonunique schema {name}: {len(candidates)}')
    return candidates[0]


IDENT = re.compile(rb'[A-Za-z_][A-Za-z0-9_:<>, \*\[\]]{0,200}\0')


def schema_enumerate(img):
    """Every schema class record with fields in .data (same record layout as schema_named)."""
    sec = next(s for s in img.sections if s['name'] == '.data')

    def ident(va):
        o = img.off(va - img.base) if img.base <= va < img.base + img.size else None
        if o is None:
            return None
        m = IDENT.match(img.blob, o)
        return m.group()[:-1].decode() if m else None
    out = {}
    dup = []
    for p in range(sec['raw'], sec['raw'] + sec['rsize'] - 64, 8):
        namep = struct.unpack_from('<Q', img.blob, p + 8)[0]
        if not img.base < namep < img.base + img.size:
            continue
        size, count = struct.unpack_from('<IH', img.blob, p + 32)
        arr = struct.unpack_from('<Q', img.blob, p + 48)[0]
        if not (0 < size < 0x100000 and 0 < count < 2000 and img.base < arr < img.base + img.size):
            continue
        name = ident(namep)
        ao = img.off(arr - img.base) if name else None
        if ao is None:
            continue
        fields = []
        for i in range(count):
            raw = img.blob[ao + i * 32:ao + i * 32 + 32]
            fn = ident(struct.unpack_from('<Q', raw)[0]) if len(raw) == 32 else None
            off = struct.unpack_from('<I', raw, 16)[0] if fn else None
            if not fn or off >= size:
                fields = None
                break
            fields.append([fn, off])
        if fields is None:
            continue
        rec = {'class_record_rva': hex(sec['va'] + p - sec['raw']), 'size': size, 'fields': fields}
        if name in out:
            dup.append(name)
        out[name] = rec
    return out, sorted(set(dup))


def schema_diff(old, new):
    a, da = schema_enumerate(old)
    b, db = schema_enumerate(new)
    changed = {}
    for name in sorted(set(a) | set(b)):
        if name not in a or name not in b:
            changed[name] = {'status': 'ADDED' if name not in a else 'REMOVED'}
            continue
        x, y = a[name], b[name]
        fx, fy = dict((n, o) for n, o in x['fields']), dict((n, o) for n, o in y['fields'])
        moved = {n: {'old': hex(fx[n]), 'new': hex(fy[n])} for n in fx.keys() & fy.keys() if fx[n] != fy[n]}
        if moved or x['size'] != y['size'] or fx.keys() != fy.keys():
            changed[name] = {'status': 'CHANGED', 'old_size': x['size'], 'new_size': y['size'], 'moved_fields': moved,
                             'added_fields': sorted(fy.keys() - fx.keys()), 'removed_fields': sorted(fx.keys() - fy.keys())}
    record_moves = {n: {'old': a[n]['class_record_rva'], 'new': b[n]['class_record_rva']} for n in a.keys() & b.keys()
                    if a[n]['class_record_rva'] != b[n]['class_record_rva']}
    return {'old_classes_with_fields': len(a), 'new_classes_with_fields': len(b), 'duplicate_names': {'old': da, 'new': db},
            'old_fields': sum(len(v['fields']) for v in a.values()), 'new_fields': sum(len(v['fields']) for v in b.values()),
            'layout_changes': changed, 'class_record_rva_moves': record_moves}, a, b


def relocate_exact(old, new, rva):
    """qualify_reader_anchors.relocate verbatim (old->new), returning a record instead of raising."""
    pattern = bytearray()
    masks = []
    for ins in md.disasm(old.read(rva, 160), old.base + rva):
        start = len(pattern)
        pattern.extend(ins.bytes)
        masks.extend([False] * ins.size)
        if (ins.group(CS_GRP_CALL) or ins.group(CS_GRP_JUMP)) and ins.imm_size:
            for i in range(ins.imm_offset, ins.imm_offset + ins.imm_size):
                masks[start + i] = True
        if any(o.type == X86_OP_MEM and o.mem.base == X86_REG_RIP for o in ins.operands):
            for i in range(ins.disp_offset, ins.disp_offset + ins.disp_size):
                masks[start + i] = True
        if ins.mnemonic == 'ret' or len(pattern) >= 128:
            break
    expr = b''.join(b'.' if mask else re.escape(bytes([byte])) for byte, mask in zip(pattern, masks))
    hits = [new.rva_of_off(m.start()) for m in re.finditer(expr, new.blob, re.DOTALL)]
    candidates = []
    for hit in hits[:8]:
        rows = []
        for ins in md.disasm(new.read(hit, len(pattern)), new.base + hit):
            rows.append({'rva': hex(ins.address - new.base), 'bytes': ins.bytes.hex(), 'mnemonic': ins.mnemonic, 'operands': ins.op_str,
                         'rip_targets': [hex(x) for x in rip_targets(new, ins)]})
        candidates.append({'rva': hex(hit), 'instructions': rows})
    return {'old_rva': hex(rva), 'new_rva': hex(hits[0]) if len(hits) == 1 else None,
            'unique_matches': len(hits), 'normalized_bytes': len(pattern), 'candidates': candidates,
            'identical_prefix_is_not_unique_function_attribution': len(hits) != 1,
            'bounded': 0 < len(hits) <= 8}


def engine2_service(engine):
    """qualify_reader_anchors.main engine2 part, same logic."""
    if not hasattr(engine.pe, 'DIRECTORY_ENTRY_EXPORT'):
        engine.pe.parse_data_directories(directories=[pefile.DIRECTORY_ENTRY['IMAGE_DIRECTORY_ENTRY_EXPORT']])
    exports = [s for s in engine.pe.DIRECTORY_ENTRY_EXPORT.symbols if s.name == b'CreateInterface']
    require(len(exports) == 1, 'CreateInterface export nonunique')
    create = exports[0].address
    ins = next(md.disasm(engine.read(create, 16), engine.base + create))
    require(ins.mnemonic == 'mov' and len(ins.operands) == 2 and ins.operands[1].type == X86_OP_MEM and ins.operands[1].mem.base == X86_REG_RIP,
            'Unexpected interface registry instruction')
    registry = ins.address + ins.size + ins.operands[1].mem.disp
    name_matches = list(re.finditer(re.escape(b'GameResourceServiceClientV001\0'), engine.blob))
    require(len(name_matches) == 1, 'Nonunique service name')
    name_va = engine.base + engine.rva_of_off(name_matches[0].start())
    registrations = []
    for section in engine.pe.sections:
        if not section.Characteristics & 0x20000000:
            continue
        raw = engine.blob[section.PointerToRawData:section.PointerToRawData + section.SizeOfRawData]
        for match in re.finditer(b'\x4c\x8d\x05.{4}\x48\x8d\x15.{4}\x48\x8d\x0d.{4}\xe9.{4}', raw, re.DOTALL):
            rva = section.VirtualAddress + match.start()
            code = match.group()
            va = engine.base + rva
            if va + 7 + struct.unpack_from('<i', code, 3)[0] != name_va:
                continue
            factory = va + 14 + struct.unpack_from('<i', code, 10)[0]
            node = va + 21 + struct.unpack_from('<i', code, 17)[0]
            ctor = va + 26 + struct.unpack_from('<i', code, 22)[0]
            ctor_code = engine.read(ctor - engine.base, 29)
            require(ctor_code[:7] == bytes.fromhex('4c894108488911') and ctor_code[7:10] == bytes.fromhex('488b05')
                    and ctor_code[14:24] == bytes.fromhex('48894110488bc148890d') and ctor_code[28] == 0xc3, 'Unexpected interface registration ABI')
            require(ctor + 14 + struct.unpack_from('<i', ctor_code, 10)[0] == registry and ctor + 28 + struct.unpack_from('<i', ctor_code, 24)[0] == registry,
                    'Constructor and CreateInterface use different registry heads')
            registrations.append({'rva': hex(rva), 'bytes': code.hex(), 'constructor_rva': hex(ctor - engine.base), 'constructor_bytes': ctor_code.hex(),
                                  'node_rva': hex(node - engine.base), 'factory_rva': hex(factory - engine.base)})
    require(len(registrations) == 1, 'Nonunique compiled registration')
    code = engine.read(factory - engine.base, 8)
    require(code[:3] == bytes.fromhex('488d05') and code[7] == 0xc3, 'Unexpected factory ABI')
    service = factory + 7 + struct.unpack_from('<i', code, 3)[0]
    vtable = engine.u64(service - engine.base)
    slot42 = engine.u64(vtable - engine.base + 42 * 8)
    return {'create_interface_rva': hex(create), 'create_instruction': bytes(ins.bytes).hex(), 'registry_rva': hex(registry - engine.base),
            'compiled_registration': registrations[0], 'factory_rva': hex(factory - engine.base), 'factory_bytes': code.hex(),
            'service_rva': hex(service - engine.base), 'vtable_rva': hex(vtable - engine.base),
            'vtable_first_slots': [hex(engine.u64(vtable - engine.base + 8 * i) - engine.base) for i in range(5)],
            'slot42_consumer_rva': hex(slot42 - engine.base), 'slot42_consumer_prefix': engine.read(slot42 - engine.base, 62).hex()}


def stage_reader_anchors(old, new, engine, porter, old_proof):
    # Reproduce the 2000922 proof's class records exactly from the old image before trusting the method.
    reproduced = {name: schema_named(old, name) == old_proof['classes'][name] for name in READER_CLASSES}
    require(all(reproduced.values()), f'schema method does not reproduce the old proof: {reproduced}')
    classes = {name: schema_named(new, name) for name in READER_CLASSES}
    comparison = {}
    for name in READER_CLASSES:
        a = {f['name']: f['offset'] for f in old_proof['classes'][name]['fields']}
        b = {f['name']: f['offset'] for f in classes[name]['fields']}
        comparison[name] = {'old_size': old_proof['classes'][name]['size'], 'new_size': classes[name]['size'],
                            'added_fields': sorted(b.keys() - a.keys()), 'removed_fields': sorted(a.keys() - b.keys()),
                            'changed_offsets': {n: {'old': a[n], 'new': b[n]} for n in a.keys() & b.keys() if a[n] != b[n]},
                            'old_class_record_rva': old_proof['classes'][name]['class_record_rva'],
                            'new_class_record_rva': classes[name]['class_record_rva']}
    # 2000922 resolvers (the 5440 keys 0x96b260/0x96b2a0 resolved to these 9DDF candidates/entries).
    resolvers = {}
    for r in (0x96aa90, 0x96aad0):
        rec = relocate_exact(old, new, r)
        p = porter.port(r)
        rec['xref_disambiguation'] = {'status': p['status'], 'new': p.get('new_hex'), 'method': p.get('fragment', {}).get('method'),
                                      'xref_votes': p.get('fragment', {}).get('xref_votes'),
                                      'fragment_linear_masked_equal': p.get('fragment', {}).get('fragment_linear_masked_equal')}
        resolvers[hex(r)] = rec
    eng = engine2_service(engine)
    require(eng == old_proof['engine2_client_service'], 'engine2 service anchors differ from the 2000922 proof (engine2 is pinned unchanged)')
    slot = porter.port(0x2538008)
    return {'schema': old_proof['schema'], 'client_sha256': new.sha256, 'engine2_sha256': engine.sha256,
            'client_build': '1.41.8.8/2000924', 'derived_from': {'client_sha256': old.sha256, 'proof_schema': old_proof['schema'],
                                                                 'old_proof_classes_reproduced_exactly_from_old_image': True},
            'classes': classes, 'class_comparison': comparison,
            'local_controller_resolvers': resolvers,
            'local_controller_resolver_key_note': 'keys are the 2000922 (9DDF) RVAs; the 2000922 proof keyed the 5440 RVAs 0x96b260/0x96b2a0 whose 9DDF images were 0x96aa90/0x96aad0',
            'local_controller_slot0': {'old_rva': '0x2538008', 'new_rva': slot.get('new_hex'), 'status': slot['status'],
                                       'method': 'exact RIP-reference votes', 'votes': slot.get('votes')},
            'engine2_client_service': eng,
            'native_attachment_or_launch': False, 'runtime_qualification': False,
            'scope': 'Class-owned registered offsets and PE registry/factory; entity-system+58 runtime layout needs exact consumer qualification.'}


# ----------------------------------------------------------------------------------------------------------------
# Stage 2: CFG + clock (compare_cfg_clock.py method) -> cfg-clock-comparison successor
# ----------------------------------------------------------------------------------------------------------------
CFG_ENTRIES = {'predicate': 0xc95150, 'visibility_caller': 0xb255f0, 'visibility_setter': 0x1e01d0, 'clock_ref_function': 0x22d750}
OLD_CLOCK_SLOT, OLD_CLOCK_REF = 0x222be98, 0x22d75d


def clock_refs(img, slot):
    result = []
    data = img.blob
    for m in re.finditer(rb'[\x48\x4c]\x8b[\x05\x0d\x15\x1d\x25\x2d\x35\x3d].{4}', data, re.DOTALL):
        at = img.rva_of_off(m.start())
        if at is None:
            continue
        if at + 7 + struct.unpack_from('<i', data, m.start() + 3)[0] != slot:
            continue
        items = list(md.disasm(img.read(at, 96), img.base + at))[:20]
        result.append({'ref_rva': hex(at), 'bytes': data[m.start():m.start() + 7].hex(),
                       'instructions': [{'rva': hex(i.address - img.base), 'bytes': i.bytes.hex(), 'mnemonic': i.mnemonic, 'operands': i.op_str} for i in items]})
    return result


def field_candidates(img, refs, disp):
    hits = []
    for ref in refs:
        first = next(md.disasm(bytes.fromhex(ref['instructions'][0]['bytes']), img.base + int(ref['ref_rva'], 16), count=1))
        target_reg = first.operands[0].reg
        for item in ref['instructions'][1:]:
            d = next(md.disasm(bytes.fromhex(item['bytes']), img.base + int(item['rva'], 16), count=1))
            if any(o.type == X86_OP_MEM and o.mem.base == target_reg and o.mem.disp == disp for o in d.operands):
                hits.append({'exact_global_ref': ref['ref_rva'], 'global_ref_bytes': ref['bytes'], 'field_offset': hex(disp), 'field_instruction': item})
                break
    return hits


def stage_cfg_clock(old, new, porter, old_proof):
    comparisons = {}
    reproduced = {}
    for name, entry in CFG_ENTRIES.items():
        p = porter.port(entry)
        require(p.get('new') is not None, f'{name}: {p["status"]}')
        a, b = serialize(old, entry), serialize(new, p['new'])
        reproduced[name] = a == old_proof['comparisons'][name]['new']
        comparisons[name] = {'old': a, 'new': b, 'full_CFG_relocation_masked_equal': a['normalized_bytes'] == b['normalized_bytes'],
                             'signature_attempts': p['fragment']['signature_attempts'], 'port_method': p['fragment']['method']}
    require(all(reproduced.values()), f'CFG serialization does not reproduce the 2000922 proof: {reproduced}')
    old_calls = [r for r in comparisons['predicate']['old']['instructions'] if r['mnemonic'] == 'call' and 'target_rva' in r]
    new_calls = [r for r in comparisons['predicate']['new']['instructions'] if r['mnemonic'] == 'call' and 'target_rva' in r]
    require(len(old_calls) == len(new_calls), 'predicate direct call count differs')
    callee_map = []
    for a, b in zip(old_calls, new_calls):
        o, n = int(a['target_rva'], 16), int(b['target_rva'], 16)
        aa, bb = serialize(old, o), serialize(new, n)
        callee_map.append({'old_call_site': a['rva'], 'new_call_site': b['rva'], 'old_entry': hex(o), 'new_entry': hex(n),
                           'full_CFG_relocation_masked_equal': aa['normalized_bytes'] == bb['normalized_bytes'], 'old': aa, 'new': bb})
    cf = comparisons['clock_ref_function']
    old_ref = next(r for r in cf['old']['instructions'] if r['rva'] == hex(OLD_CLOCK_REF))
    require(old_ref['rip_rvas'] == [hex(OLD_CLOCK_SLOT)], 'old clock reference differs from the 2000922 proof')
    ordinal = cf['old']['instructions'].index(old_ref)
    new_ref = cf['new']['instructions'][ordinal]
    require(new_ref['mnemonic'] == 'mov' and len(new_ref['rip_rvas']) == 1, 'new clock reference is not a single RIP mov')
    new_slot = int(new_ref['rip_rvas'][0], 16)
    refs = {'old': clock_refs(old, OLD_CLOCK_SLOT), 'new': clock_refs(new, new_slot)}
    votes = porter.port(OLD_CLOCK_SLOT)
    clock = {'old_slot': hex(OLD_CLOCK_SLOT), 'new_slot': hex(new_slot), 'old_exact_ref': old_ref, 'new_same_instruction_ref': new_ref,
             'function_CFG_equal': cf['full_CFG_relocation_masked_equal'], 'old_refs_count': len(refs['old']), 'new_refs_count': len(refs['new']),
             'independent_rip_reference_votes': {'status': votes['status'], 'new': votes.get('new_hex'), 'votes': votes.get('votes'),
                                                 'agrees_with_same_instruction': votes.get('new') == new_slot},
             'field_access_candidates': {}}
    require(votes.get('new') == new_slot, 'clock slot: same-instruction and RIP-vote methods disagree')
    for disp, label in [(4, 'frame'), (0x30, 'time'), (0x44, 'server_tick')]:
        options = {k: field_candidates(img, refs[k], disp) for k, img in (('old', old), ('new', new))}
        require(options['old'] and options['new'], f'no exact clock field candidate for {label}')
        clock['field_access_candidates'][label] = {'old_count': len(options['old']), 'new_count': len(options['new']),
                                                   'old': options['old'][:5], 'new': options['new'][:5]}
    return {'schema': old_proof['schema'], 'native_calls': False, 'binary_modified': False,
            'inputs': {'old': {'path': str(old.path), 'sha256': old.sha256}, 'new': {'path': str(new.path), 'sha256': new.sha256}},
            'bounded_CFG': {'max_byte_span_per_function': MAX_CFG_BYTES, 'max_instructions_per_function': MAX_CFG_INSTRUCTIONS},
            'old_side_reproduces_2000922_proof_new_side': reproduced,
            'comparisons': comparisons, 'predicate_callees_by_exact_call_position': callee_map, 'clock': clock,
            'limits': old_proof['limits']}


# ----------------------------------------------------------------------------------------------------------------
# Stage 3: static dependencies successor (body-predicate static-dependencies schema)
# ----------------------------------------------------------------------------------------------------------------
def stage_static_dependencies(old, new, engine, porter, old_deps, schema_new, cfg_proof):
    def P(rva):
        r = porter.port(rva)
        require(r.get('new') is not None, f'{rva:#x}: {r["status"]} {r.get("reason", "")}')
        return r

    def cfg_equal(o, n):
        return serialize(old, o)['normalized_bytes'] == serialize(new, n)['normalized_bytes']
    pred_old = int(old_deps['predicate']['rva'], 16)
    vt_old = int(old_deps['predicate']['primary_pawn_vtable'], 16)
    slot = int(old_deps['predicate']['slot_byte_offset'], 16)
    require(old.u64(vt_old + slot) - old.base == pred_old and old.read(pred_old, 32).hex() == old_deps['predicate']['prologue32'],
            'old predicate proof not reproduced')
    pred, vt = P(pred_old), P(vt_old)
    require(new.u64(vt['new'] + slot) - new.base == pred['new'], 'new pawn vtable slot does not point at the ported predicate')
    machine = []
    for a in old_deps['entity_system_reconciliation']['machine_anchors']:
        r = P(int(a['rva'], 16))
        ins = new.decode(r['new'])
        require(norm(old, old.decode(int(a['rva'], 16))) == norm(new, ins), 'entity initializer instruction differs')
        machine.append({'rva': hex(r['new']), 'bytes': ins.bytes.hex(), 'instruction': ins.mnemonic + ' ' + ins.op_str,
                        'rip_target_rvas': [hex(x) for x in rip_targets(new, ins)], 'old_rva': a['rva'], 'old_bytes': a['bytes']})
    system = int(machine[1]['rip_target_rvas'][0], 16)
    chunks = int(machine[4]['rip_target_rvas'][0], 16)
    gs = P(int(old_deps['entity_system_reconciliation']['system_global'], 16))
    gc = P(int(old_deps['entity_system_reconciliation']['chunks_base_global'], 16))
    require(gs['new'] == system and gc['new'] == chunks, 'entity globals: initializer and RIP-vote methods disagree')
    init_entry = P(0x15b59e0)
    clock_ref = P(int(old_deps['clock']['getter_ref_rva'], 16))
    cins = new.decode(clock_ref['new'])
    new_slot = rip_targets(new, cins)[0]
    require(hex(new_slot) == cfg_proof['clock']['new_slot'], 'clock slot differs between stages')
    field_anchors = []
    for fa in old_deps['clock']['field_anchors']:
        rows = []
        for ins in fa['instructions']:
            r = P(int(ins['rva'], 16))
            ni = new.decode(r['new'])
            require(norm(old, old.decode(int(ins['rva'], 16))) == norm(new, ni), 'clock field anchor instruction differs')
            rows.append({'rva': hex(r['new']), 'bytes': ni.bytes.hex(), 'text': ni.mnemonic + ' ' + ni.op_str})
        require(rip_targets(new, new.decode(int(rows[0]['rva'], 16))) == [new_slot], 'clock field anchor does not load the new slot')
        field_anchors.append({'slot': hex(new_slot), 'field': fa['field'], 'instructions': rows})
    cc = {k: P(int(v, 16)) for k, v in old_deps['consumer_candidate'].items() if k != 'runtime_membership'}
    scene = {'consumer_226240': P(0x226240), 'scene_owner_21c710': P(0x21c710), 'resolver_96aad0': P(0x96aad0)}
    scene_eq = {k: cfg_equal(int(v['old'], 16), v['new']) for k, v in scene.items()}
    raw_eq = {'setter_1e01d0': cfg_equal(0x1e01d0, cc['setter']['new']), 'caller_b255f0': cfg_equal(0xb255f0, cc['entry']['new'])}

    def field_name(cls, off):
        names = [n for n, o in schema_new[cls]['fields'] if o == off]
        return names[0] if len(names) == 1 else names
    deps = json.loads(json.dumps(old_deps))
    deps['images'] = {'client': {'path': str(new.path), 'sha256': new.sha256}, 'engine2': {'path': str(engine.path), 'sha256': engine.sha256},
                      'cs2': dict(old_deps['images']['cs2'], note='cs2.exe is not part of the client port; re-hash the installed executable before any native use')}
    deps['predicate'].update(rva=hex(pred['new']), primary_pawn_vtable=hex(vt['new']), prologue32=new.read(pred['new'], 32).hex())
    deps['scene_identity']['evidence'] = (f'predicate {pred["new"]:X}; named C_BaseEntity/CGameSceneNode schemas unchanged '
                                          f'(0x330={field_name("C_BaseEntity", 0x330)}, 0x30={field_name("CGameSceneNode", 0x30)}); '
                                          f'complete CFG equal {scene_eq}; ports {[hex(v["new"]) for v in scene.values()]}')
    deps['entity_system_reconciliation'].update(system_global=hex(system), chunks_base_global=hex(chunks), machine_anchors=machine,
                                                initializer_entry={'old': '0x15b59e0', 'new': hex(init_entry['new'])},
                                                explicit_program_decompile=None,
                                                explicit_program_decompile_note='2000922 Ghidra decompile not regenerated; replaced by masked instruction equality plus independent RIP-reference votes')
    deps['clock'].update(slot_rva=hex(new_slot), getter_ref_rva=hex(clock_ref['new']), getter_ref_bytes=cins.bytes.hex(), field_anchors=field_anchors)
    deps['raw_component']['evidence'] = f'complete normalized CFG equal {raw_eq}; optional unreadable fields retained null'
    for k, r in cc.items():
        deps['consumer_candidate'][k] = hex(r['new'])
    deps['evidence'] = []
    deps['derived_from'] = {'client_sha256': old.sha256, 'schema': old_deps['schema'], 'method': 'tools/upgrader/port/port_client_static.py'}
    deps['equalities'] = {'scene_consumers_cfg_equal': scene_eq, 'raw_component_cfg_equal': raw_eq,
                          'predicate_fragment_equal': pred['fragment'].get('fragment_linear_masked_equal'),
                          'entity_globals_two_methods_agree': True, 'clock_slot_two_methods_agree': True}
    require(all(scene_eq.values()) and all(raw_eq.values()), 'a body consumer function body changed')
    return deps


# ----------------------------------------------------------------------------------------------------------------
# Stage 4: client-pinned toolchain inventory, anchor diff, successor constants
# ----------------------------------------------------------------------------------------------------------------
SCAN_ROOTS = ['C:/demoparser/DemoWriter/tools', 'C:/demoparser/DemoWriter/reports/build-transition-14188-20261001',
              'H:/ag2-parity/native-finalization-20260930']
SCAN_EXT = {'.py', '.ps1', '.psm1', '.rs', '.js', '.ts', '.cs', '.cpp', '.h', '.toml'}
SCAN_SKIP_DIRS = {'__pycache__', 'target', '.git', 'node_modules'}

# Module attribution. Values below appear in 2000922-pinned files but are NOT 2000922 client.dll RVAs
# (each value was classified in client 9DDF, server 3541E46A, engine2, animationsystem and clients 5440/9B4F/EB465,
# and read in its source line context).
NOT_CLIENT_9DDF = {
    'engine2 (unchanged D51F38D0)': [0x409390, 0x6972b8, 0x1b1420, 0x622dc0, 0x57a540, 0x1b1b20, 0x1b1b36, 0x28f20, 0x2d8e0, 0x35070,
                                      0x35087, 0x351a0, 0x35359, 0x35620, 0x537308, 0x61f1a0, 0x61f3a0, 0x699f88, 0x69a188, 0x69a1bc,
                                      0x69a3bc, 0x69b1b8, 0x69b3b8, 0x91afc0, 0x91b1c0, 0x2c355c],
    'animationsystem (unchanged 7B210F73)': [0x21b30, 0x6db90, 0x6abf0, 0x6acc0, 0x7230a8, 0x7232d0, 0x8375f8, 0x825b0],
    'server 3541E46A (2000922 server; out of client scope)': [0xadaaa0, 0xac1a90, 0xb15410],
    'older client builds (5440/9B4F/EB465/12E4/A0C1 profiles kept for history)': [
        0x22d28d, 0x222bf88, 0xac1d30, 0x80ca80, 0x81e2e0, 0xa9ef70, 0xc79c70, 0x1772bf0, 0x21c0d0, 0x96b260, 0x96b2a0,
        0x22c390, 0x22d1ad, 0x22fa30, 0xa82ca0, 0xac0350, 0xac0360, 0xac13c0, 0x20b57c0, 0x2226f08, 0x2227f08, 0x2229f88, 0x165c2d0],
}
NOT_CLIENT_INDEX = {v: k for k, vs in NOT_CLIENT_9DDF.items() for v in vs}
# Mid-function instructions and unwind-less leaf entries that are genuine 2000922 anchors (each checked in context:
# native_build_14188 entity initializer, direct_pe_proof snippets, clock getter/field refs, leaf vtable-slot targets).
CLIENT_MID_ALLOW = {0x1bd5fa, 0x1bd60a, 0x22d75d, 0xb12b0f, 0xb12b43, 0xb15dbc, 0x15b5a5f, 0x15b5a66, 0x15b5a6d, 0x15b5a70, 0x15b5a74,
                    0x3e6a70, 0x9342a0, 0xaa2590, 0x164db0, 0xca1910, 0x1773130, 0x44a100, 0x21c710,
                    0xb25686, 0xb2568c, 0xb256a9, 0xb256ae, 0x1528aa, 0x1e8b25, 0x76e40}
STRONG = {'function_entry', 'rtti_vtable', 'rtti_locator', 'rtti_type_descriptor', 'rtti_hierarchy', 'rtti_vtable_slot', 'rip_global'}
# Anchors the three core proofs depend on even where no tool spells them out literally.
PROOF_ANCHORS = {0xc95150: 'body predicate (pawn vtable slot 0x370)', 0xb255f0: 'visibility caller', 0x1e01d0: 'visibility setter',
                 0x22d750: 'clock getter function', 0x22d75d: 'clock getter RIP ref', 0x222be98: 'clock pointer slot',
                 0x15b59e0: 'entity-system initializer', 0x23b67f0: 'entity system global', 0x236a9e0: 'entity chunks base global',
                 0x96aad0: 'local controller resolver', 0x96aa90: 'local controller resolver twin', 0x2538008: 'local controller slot0',
                 0x226240: 'entity identity consumer', 0x21c710: 'scene parent owner consumer', 0x1c87328: 'C_CSPlayerPawn primary vtable',
                 0xb25686: 'predicate vcall', 0xb2568c: 'predicate return pc', 0xb256a9: 'setter call', 0xb256ae: 'setter return pc',
                 0x3e6a70: 'object visibility setter', 0x1528aa: 'clock frame ref', 0x1e8b25: 'clock time ref', 0x76e40: 'clock tick ref'}

HEX_RE = re.compile(r'(?<![0-9A-Za-z_])0[xX]([0-9a-fA-F][0-9a-fA-F_]{3,10})(?![0-9A-Za-z_])')
LABEL_RE = re.compile(r'([A-Za-z_][A-Za-z0-9_]*)["\']?\s*[:=]\s*["\']?(?:\(|\[)?\s*["\']?0[xX]([0-9a-fA-F_]+)')
PYHEX_RE = re.compile(r'["\']([0-9a-fA-F]{6,256})["\']')
RSARR_RE = re.compile(r'\[\s*((?:(?:0x[0-9a-fA-F]{1,2}|0)\s*,\s*){2,}(?:0x[0-9a-fA-F]{1,2}|0)\s*,?\s*)\]')
LABEL_NOISE = {'usize', 'u64', 'u32', 'old', 'new', 'rva', 'value', 'v', 'x', 'r', 'at', 'address'}
SHA_TAGS = {'2000922 client 9DDF30D6': '9ddf30d6', '2000924 client D7DB25D4': 'd7db25d4', 'server 3541E46A (2000922)': '3541e46a',
            'engine2 D51F38D0': 'd51f38d0', 'animationsystem 7B210F73': '7b210f73', 'schemasystem F362C13A': 'f362c13a'}


def scan_files(roots, needle):
    out = []
    for r in roots:
        for d, dirs, fs in os.walk(r):
            dirs[:] = [x for x in dirs if x not in SCAN_SKIP_DIRS]
            for f in fs:
                if os.path.splitext(f)[1].lower() not in SCAN_EXT:
                    continue
                p = os.path.join(d, f).replace('\\', '/')
                if Path(p).resolve().parent == Path(__file__).resolve().parent:
                    continue   # this porter and its siblings are not consumers of the old client
                try:
                    b = open(p, 'rb').read()
                except OSError:
                    continue
                if needle in b.lower():
                    out.append(p)
    return sorted(set(out))


def parse_file(path):
    text = Path(path).read_text(encoding='utf-8', errors='replace')
    values = {}
    for ln, line in enumerate(text.splitlines(), 1):
        labels = {}
        for m in LABEL_RE.finditer(line):
            s = m.group(2).replace('_', '')
            if len(s) <= 8:
                if m.group(1).lower() not in LABEL_NOISE:
                    labels[int(s, 16)] = m.group(1)
        for m in HEX_RE.finditer(line):
            s = m.group(1).replace('_', '')
            if len(s) > 8:
                continue
            v = int(s, 16)
            if 0x10000 <= v < 0x3000000:
                e = values.setdefault(v, {'lines': [], 'labels': set()})
                if len(e['lines']) < 12:
                    e['lines'].append(ln)
                if v in labels:
                    e['labels'].add(labels[v])
    patterns = set()
    for m in PYHEX_RE.finditer(text):
        s = m.group(1)
        if len(s) % 2 == 0 and len(s) != 64:
            patterns.add(bytes.fromhex(s))
    for m in RSARR_RE.finditer(text):
        items = [x.strip() for x in m.group(1).split(',') if x.strip()]
        patterns.add(bytes(int(x, 16) if x.lower().startswith('0x') else int(x) for x in items))
    tags = [k for k, v in SHA_TAGS.items() if v in text.lower()]
    proofs = sorted(set(re.findall(r'(reader-static-anchors-v1\.json|cfg-clock-comparison\.json|static-dependencies-14188\.json)', text)))
    return values, patterns, tags, proofs


def attribute(v, cls):
    if v in NOT_CLIENT_INDEX:
        return False, NOT_CLIENT_INDEX[v]
    if cls in STRONG:
        return True, cls
    if cls in ('instruction', 'text_no_pdata') and (v in CLIENT_MID_ALLOW or v in PROOF_ANCHORS):
        return True, cls + ' (allow-listed 2000922 anchor)'
    if cls in ('instruction', 'text_no_pdata'):
        return False, cls + ' without 2000922 corroboration (handle, bound, test fake or other-module value)'
    return False, cls


def stage_inventory(old, new, porter, roots):
    needle = old.sha256[:8].lower().encode()
    files = scan_files(roots, needle)
    parsed = {f: parse_file(f) for f in files}
    every = set(PROOF_ANCHORS)
    for f, (vals, _, _, _) in parsed.items():
        every |= set(vals)
    classes = {}
    for v in sorted(every):
        try:
            classes[v] = porter.classify_old(v)
        except Fail as e:
            classes[v] = 'unreadable: ' + str(e)
    attributed, excluded = {}, {}
    for v, cls in classes.items():
        ok, why = attribute(v, cls)
        (attributed if ok else excluded)[v] = why
    anchors = {}
    for v in sorted(attributed):
        r = porter.port(v)
        f = r.get('fragment') or {}
        labels = set()
        users = 0
        for path, (vals, _, _, _) in parsed.items():
            if v in vals:
                labels |= vals[v]['labels']
                users += 1
        if v in PROOF_ANCHORS:
            labels.add(PROOF_ANCHORS[v])
        entry = {'old': hex(v), 'new': r.get('new_hex'), 'status': r['status'], 'kind': r.get('old_class'), 'labels': sorted(labels),
                 'method': f.get('method') or r.get('kind'), 'used_by_files': users}
        if 'reason' in r:
            entry['reason'] = r['reason']
        if f:
            entry['function_body_masked_equal'] = f.get('fragment_linear_masked_equal')
            entry['fragment_scope'] = f.get('fragment_scope')
            if f.get('xref_votes'):
                entry['xref_votes'] = {k: len(x) for k, x in f['xref_votes'].items()}
            entry['signature_hits'] = [x['hit_count'] for x in f.get('signature_attempts', [])]
        if r.get('old_class') in ('function_entry', 'text_no_pdata') and r.get('new') is not None:
            entry['bounded_cfg_masked_equal'] = serialize(old, v)['normalized_bytes'] == serialize(new, r['new'])['normalized_bytes']
        for k in ('votes', 'agreeing_votes', 'old_exact_rip_refs', 'type_name', 'old_candidates', 'new_candidates', 'old_bytes', 'new_bytes',
                  'old_vtable', 'slot_byte_offset'):
            if k in r:
                entry[k] = r[k]
        anchors[hex(v)] = entry
    slot_checks = []
    for vt_hex, e in anchors.items():
        if e['kind'] != 'rtti_vtable' or e['new'] is None:
            continue
        vt, nvt = int(vt_hex, 16), int(e['new'], 16)
        for i in range(0, 512):
            try:
                t = old.u64(vt + 8 * i) - old.base
            except Fail:
                break
            if not old.is_text(t):
                break
            if hex(t) in anchors and anchors[hex(t)]['new'] is not None:
                n = new.u64(nvt + 8 * i) - new.base
                slot_checks.append({'vtable': vt_hex, 'slot_byte_offset': hex(8 * i), 'old_target': hex(t), 'new_target': hex(n),
                                    'agrees_with_ported_function': hex(n) == anchors[hex(t)]['new']})
    tools = []
    for path, (vals, patterns, tags, proofs) in parsed.items():
        client_vals = [v for v in vals if v in attributed]
        changes, same, blockers = [], [], []
        for v in sorted(client_vals):
            e = anchors[hex(v)]
            row_ = {'old': hex(v), 'new': e['new'], 'status': e['status'], 'labels': sorted(vals[v]['labels']), 'lines': vals[v]['lines']}
            if e['status'] == 'MOVED':
                changes.append(row_)
            elif e['status'] == 'SAME':
                same.append(hex(v))
            else:
                blockers.append(row_)
        pat_rows = []
        for p in sorted(patterns, key=lambda x: (len(x), x)):
            if len(p) < 3:
                continue
            for v in client_vals:
                try:
                    if old.read(v, len(p)) != p:
                        continue
                except Fail:
                    continue
                e = anchors[hex(v)]
                nb = new.read(int(e['new'], 16), len(p)).hex() if e['new'] else None
                pat_rows.append({'at_old': hex(v), 'at_new': e['new'], 'old_bytes': p.hex(), 'new_bytes': nb,
                                 'status': 'SAME' if nb == p.hex() else ('CHANGED' if nb else e['status'])})
        other = sorted({NOT_CLIENT_INDEX[v] for v in vals if v in NOT_CLIENT_INDEX})
        tools.append({'file': path, 'sha256': sha(path), 'pinned_hashes': tags, 'proof_files_referenced': proofs,
                      'client_constants': len(client_vals), 'moved_constants': changes, 'same_constants': same,
                      'blocked_constants': blockers, 'byte_patterns': pat_rows,
                      'byte_patterns_changed': [p for p in pat_rows if p['status'] != 'SAME'],
                      'other_module_constants': other,
                      'also_pins_changed_server': 'server 3541E46A (2000922)' in tags,
                      'needs_successor': True,
                      'successor_edits': {'client_sha_pin': 1, 'moved_constants': len(changes),
                                          'changed_byte_patterns': len([p for p in pat_rows if p['status'] != 'SAME']),
                                          'proof_file_pins': len(proofs)}})
    return files, classes, attributed, excluded, anchors, slot_checks, tools


# ----------------------------------------------------------------------------------------------------------------
def write_new(path, obj):
    path = Path(path)
    with path.open('x', encoding='utf-8') as f:
        f.write(json.dumps(obj, indent=1, default=lambda o: sorted(o) if isinstance(o, set) else str(o)) + '\n')
    return {'path': str(path), 'sha256': sha(path)}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    R = ROOT / 'reports'
    ap.add_argument('--old-client', type=Path, default=R / 'build-transition-14188-20261001/inputs/client_9ddf30d68b8ef666.dll')
    ap.add_argument('--old-client-sha', default='9DDF30D68B8EF66607783D418C4F74A6004CF2104572E6C630625E52C1C1202D')
    ap.add_argument('--new-client', type=Path, default=R / 'build-transition-2000924-20261002/inputs/client_d7db25d48f1d10c5.dll')
    ap.add_argument('--engine2', type=Path, default=R / 'build-transition-2000924-20261002/inputs/engine2_d51f38d013adc2e9.dll')
    ap.add_argument('--manifest', type=Path, default=R / 'build-transition-2000924-20261002/installed-build-manifest.json')
    ap.add_argument('--manifest-sha', default='C15FF494441F490E0CB471F5D209A2162EFA1B58B1F7C2EDC8BAF02AAC94DC9A')
    ap.add_argument('--old-reader-anchors', type=Path, default=R / 'build-transition-14188-20261001/reader-static-anchors-v1.json')
    ap.add_argument('--old-reader-anchors-sha', default='F4F9E65EBDEC45FDF7A0E17F43688A78E6C322E5C71F48FCE96468E6F2729B6C')
    ap.add_argument('--old-cfg-clock', type=Path, default=R / 'presentation-debug-20260930/client-9ddf-body-static-compatibility-20261001/cfg-clock-comparison.json')
    ap.add_argument('--old-cfg-clock-sha', default='A6B0BCF5583DDEC8EA1980DF3642A87A136D414FEB903D3B3D9C56B16CF4C69F')
    ap.add_argument('--old-static-deps', type=Path, default=R / 'presentation-debug-20260930/body-predicate-diagnostic-14188-v1-20261001/static-dependencies-14188.json')
    ap.add_argument('--old-static-deps-sha', default='4FDE212DB16D99BB4F9E64AC8374653E18A7199EECAECB8BFC34BE288D1A3E5E')
    ap.add_argument('--scan-root', action='append', default=None)
    ap.add_argument('--out-dir', type=Path, default=R / 'build-transition-2000924-20261002/client-static')
    ap.add_argument('--tag', default='2000924')
    a = ap.parse_args()
    started = dt.datetime.now(dt.timezone.utc).isoformat()
    require(sha(a.manifest) == a.manifest_sha.upper(), 'installed-build manifest changed')
    manifest = json.loads(a.manifest.read_text(encoding='utf-8'))
    pinned = {Path(f['snapshot']).name: f['sha256'] for f in manifest['files']}
    new = Image(a.new_client, pinned[a.new_client.name])
    engine = Image(a.engine2, pinned[a.engine2.name])
    old = Image(a.old_client, a.old_client_sha)
    for p, h in [(a.old_reader_anchors, a.old_reader_anchors_sha), (a.old_cfg_clock, a.old_cfg_clock_sha), (a.old_static_deps, a.old_static_deps_sha)]:
        require(sha(p) == h.upper(), f'old proof changed: {p}')
    old_reader = json.loads(a.old_reader_anchors.read_text(encoding='utf-8'))
    old_cfg = json.loads(a.old_cfg_clock.read_text(encoding='utf-8'))
    old_deps = json.loads(a.old_static_deps.read_text(encoding='utf-8'))
    require(old_reader['client_sha256'] == old.sha256 and old_cfg['inputs']['new']['sha256'] == old.sha256
            and old_deps['images']['client']['sha256'] == old.sha256, 'old proofs are not bound to the old client')
    out = a.out_dir
    out.mkdir(parents=True, exist_ok=True)
    porter = Porter(old, new)

    schema_summary, schema_old, schema_new = schema_diff(old, new)
    reader = stage_reader_anchors(old, new, engine, porter, old_reader)
    cfgc = stage_cfg_clock(old, new, porter, old_cfg)
    deps = stage_static_dependencies(old, new, engine, porter, old_deps, schema_new, cfgc)
    files, classes, attributed, excluded, anchors, slot_checks, tools = stage_inventory(old, new, porter, a.scan_root or SCAN_ROOTS)

    written = {}
    written['reader'] = write_new(out / f'reader-static-anchors-{a.tag}-v1.json', reader)
    written['cfg_clock'] = write_new(out / f'cfg-clock-comparison-{a.tag}-v1.json', cfgc)
    deps['evidence'] = [{'path': written['reader']['path'], 'sha256': written['reader']['sha256']},
                        {'path': written['cfg_clock']['path'], 'sha256': written['cfg_clock']['sha256']}]
    written['static_deps'] = write_new(out / f'static-dependencies-{a.tag}-v1.json', deps)
    written['schema_diff'] = write_new(out / f'schema-diff-{a.tag}-v1.json', {
        'schema': 'client-schema-full-diff.v1', 'old_client_sha256': old.sha256, 'new_client_sha256': new.sha256, **schema_summary})
    counts = {}
    for e in anchors.values():
        counts[e['status']] = counts.get(e['status'], 0) + 1
    diff = {'schema': 'client-static-anchor-diff.v1', 'old_client_sha256': old.sha256, 'new_client_sha256': new.sha256,
            'old_build': manifest['previous_build'], 'new_build': manifest['current_build'],
            'status_counts': counts,
            'moved': {k: {'new': v['new'], 'labels': v['labels'], 'kind': v['kind']} for k, v in anchors.items() if v['status'] == 'MOVED'},
            'ambiguous_or_missing': {k: v for k, v in anchors.items() if v['status'] not in ('SAME', 'MOVED')},
            'body_changed_but_mapped': {k: v for k, v in anchors.items()
                                        if v['status'] in ('SAME', 'MOVED') and (v.get('function_body_masked_equal') is False or v.get('bounded_cfg_masked_equal') is False)},
            'single_vote_resolutions': {k: v['xref_votes'] for k, v in anchors.items() if v.get('xref_votes') and sum(v['xref_votes'].values()) == 1},
            'schema_layout_changes': len(schema_summary['layout_changes']),
            'schema_class_record_moves': schema_summary['class_record_rva_moves'],
            'core_proof_values': {
                'clock_slot': {'old': cfgc['clock']['old_slot'], 'new': cfgc['clock']['new_slot']},
                'clock_getter_ref': {'old': hex(OLD_CLOCK_REF), 'new': cfgc['clock']['new_same_instruction_ref']['rva'],
                                     'old_bytes': cfgc['clock']['old_exact_ref']['bytes'], 'new_bytes': cfgc['clock']['new_same_instruction_ref']['bytes']},
                'entity_system_global': {'old': old_deps['entity_system_reconciliation']['system_global'], 'new': deps['entity_system_reconciliation']['system_global']},
                'entity_chunks_global': {'old': old_deps['entity_system_reconciliation']['chunks_base_global'], 'new': deps['entity_system_reconciliation']['chunks_base_global']},
                'entity_initializer_machine_anchors': [{'old': m['old_rva'], 'new': m['rva'], 'old_bytes': m['old_bytes'], 'new_bytes': m['bytes']}
                                                       for m in deps['entity_system_reconciliation']['machine_anchors']],
                'predicate': {'old': old_deps['predicate']['rva'], 'new': deps['predicate']['rva'],
                              'old_prologue32': old_deps['predicate']['prologue32'], 'new_prologue32': deps['predicate']['prologue32']},
                'pawn_vtable': {'old': old_deps['predicate']['primary_pawn_vtable'], 'new': deps['predicate']['primary_pawn_vtable']},
                'local_controller_resolver': {'old': '0x96aad0', 'new': reader['local_controller_resolvers']['0x96aad0']['new_rva']},
                'local_controller_slot0': {'old': '0x2538008', 'new': reader['local_controller_slot0']['new_rva']}},
            'vtable_slot_checks': slot_checks,
            'anchors': anchors,
            'attribution': {'scanned_files': len(files), 'client_anchor_values': len(attributed),
                            'not_client_9ddf_table': {k: [hex(x) for x in v] for k, v in NOT_CLIENT_9DDF.items()},
                            'excluded_values': {hex(v): why for v, why in sorted(excluded.items())}},
            'not_portable_statically': [
                'Runtime values behind the ported globals (entity-system pointer, clock pointer contents, controller slot contents) need a live read; only their RVAs and accessing instructions are proved here.',
                'Hook prologue bytes are proved only for the bytes each tool pins; detour safety of a body-changed function is not proved.',
                'engine2/animationsystem/schemasystem constants are unchanged binaries and are not re-derived beyond the engine2 service equality check.',
                'server.dll changed (3541E46A -> 098D4DDD); server-pinned RVAs (runcommand/give/pickup) are out of this client port.',
                'The 2000922 Ghidra decompile evidence (ghidra-anchor-*.json, ghidra-chunk-base-install.json) is not regenerated.']}
    written['anchor_diff'] = write_new(out / f'anchor-diff-{a.tag}-v1.json', diff)
    succ = {'schema': 'client-pinned-toolchain-successors.v1', 'old_client_sha256': old.sha256, 'new_client_sha256': new.sha256,
            'scan_roots': a.scan_root or SCAN_ROOTS, 'files_scanned_with_old_client_pin': len(files),
            'proof_successors': {'reader-static-anchors-v1.json': written['reader'], 'cfg-clock-comparison.json': written['cfg_clock'],
                                 'static-dependencies-14188.json': written['static_deps']},
            'files': sorted(tools, key=lambda t: (-len(t['moved_constants']) - len(t['byte_patterns_changed']), t['file']))}
    groups = {}
    for t in tools:
        key = json.dumps({'moved_constants': [[c['old'], c['new']] for c in t['moved_constants']],
                          'changed_byte_patterns': [[p['at_old'], p['old_bytes'], p['new_bytes']] for p in t['byte_patterns_changed']],
                          'proof_files': t['proof_files_referenced']}, sort_keys=True)
        groups.setdefault(key, []).append(t['file'])
    succ['change_groups'] = [dict(json.loads(k), file_count=len(v), files=sorted(v))
                             for k, v in sorted(groups.items(), key=lambda kv: -len(kv[1]))]
    succ['totals'] = {'files_needing_successor': len(tools),
                      'files_with_moved_constants': sum(1 for t in tools if t['moved_constants']),
                      'files_with_changed_byte_patterns': sum(1 for t in tools if t['byte_patterns_changed']),
                      'files_referencing_core_proofs': sum(1 for t in tools if t['proof_files_referenced']),
                      'files_sha_pin_only': sum(1 for t in tools if not t['moved_constants'] and not t['byte_patterns_changed'] and not t['proof_files_referenced']),
                      'files_also_pinning_changed_server': sum(1 for t in tools if t['also_pins_changed_server']),
                      'files_with_blocked_constants': sum(1 for t in tools if t['blocked_constants'])}
    succ['mechanical_rule'] = ('For each file: replace the client SHA-256 9DDF30D6... with D7DB25D4... (case preserved); replace each moved '
                               'constant by numeric value of the hex literal on the listed lines (forms 0x1C87328 / 0x01c8_7328 / "0x1c87328"); '
                               'replace each changed byte pattern; repoint referenced proof files to the proof_successors paths and SHA-256s. '
                               'Field offsets: none change (schema-diff shows 0 layout changes in 714 classes / 4623 fields).')
    written['successors'] = write_new(out / f'successor-constants-{a.tag}-v1.json', succ)
    summary = {'schema': 'client-static-port-run.v1', 'started_utc': started, 'finished_utc': dt.datetime.now(dt.timezone.utc).isoformat(),
               'script': {'path': str(Path(__file__).resolve()), 'sha256': sha(__file__)},
               'inputs': {'old_client': {'path': str(old.path), 'sha256': old.sha256}, 'new_client': {'path': str(new.path), 'sha256': new.sha256},
                          'engine2': {'path': str(engine.path), 'sha256': engine.sha256}, 'manifest': {'path': str(a.manifest), 'sha256': sha(a.manifest)}},
               'native_launch': False, 'process_attach': False, 'outputs': written, 'status_counts': counts,
               'moved': {k: v['new'] for k, v in diff['moved'].items()}, 'ambiguous_or_missing': list(diff['ambiguous_or_missing']),
               'schema_layout_changes': len(schema_summary['layout_changes'])}
    for img in (old, new, engine):
        require(sha(img.path) == img.sha256, f'input changed during port: {img.path}')
    written['summary'] = write_new(out / f'port-run-{a.tag}-v1.json', summary)
    print(json.dumps({'outputs': written, 'status_counts': counts, 'moved': summary['moved'],
                      'ambiguous_or_missing': summary['ambiguous_or_missing'], 'schema_layout_changes': summary['schema_layout_changes']}, indent=1))


if __name__ == '__main__':
    try:
        main()
    except Fail as e:
        print(json.dumps({'status': 'FAILED_CLOSED', 'reason': str(e)}))
        sys.exit(2)
