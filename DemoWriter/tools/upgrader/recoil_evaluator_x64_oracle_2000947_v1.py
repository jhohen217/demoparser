"""CPU-emulate the pinned evaluator suffix; never load a game DLL or process.

The instruction stream selects/extrapolates the supplied cache samples, clamps,
interpolates, cuts off and doubles. Only the three imported scalar math routines
use Python math at their float32 ABI. This is an independent machine-arithmetic
oracle, not a native capture or proof of tier0 transcendental bit exactness.
"""
import math
import struct
from pathlib import Path

import unicorn
from unicorn import x86_const as reg

from .audit_native_aim_parameter_writer_2000947_v1 import CLIENT_SHA
from .current_capture_2000938 import destination_dockcase_v1 as io
from .port.port_client_static import Image, cfg
from .source_aim_values_v1 import f32
from .recoil_cache_values_2000947_v1 import vector


class Oracle:
    STACK = 0x700000000000
    HEAP = 0x600000000000
    TRAPS = 0x500000000000

    def __init__(self, client):
        io.require(unicorn.__version__ == '2.1.4', 'Pinned Unicorn2.1.4 required')
        self.image = Image(Path(client), CLIENT_SHA)
        image = self.image
        self.uc = unicorn.Uc(unicorn.UC_ARCH_X86, unicorn.UC_MODE_64)
        self.uc.mem_map(image.base, (image.size+4095)//4096*4096)
        self.uc.mem_write(image.base, image.pe.get_memory_mapped_image())
        self.uc.mem_map(self.STACK, 0x40000)
        self.uc.mem_map(self.HEAP, 0x10000)
        self.uc.mem_map(self.TRAPS, 0x1000)
        image.pe.parse_data_directories(directories=[1])
        imports = {symbol.name.decode(): symbol.address for entry in image.pe.DIRECTORY_ENTRY_IMPORT
                   for symbol in entry.imports if symbol.name and entry.dll.lower() == b'tier0.dll'}
        self.traps = {}
        for index, name in enumerate(('V_sincosf', 'V_atan2f', 'V_powf')):
            target = self.TRAPS+index*16
            self.uc.mem_write(imports[name], struct.pack('<Q', target))
            self.uc.mem_write(target, b'\xc3')
            self.traps[target] = name
        allowed = set()
        for entry in (0x849bc0, 0x1740360, 0x1742120, 0x173f750, 0x1581b0, 0x1a054d4):
            instructions, _ = cfg(image, entry)
            allowed.update(ins.address for ins in instructions)
        self.allowed = allowed
        self.uc.hook_add(unicorn.UC_HOOK_CODE, self._instruction)
        self.error = None
        self.calls = {}
        self.instructions = 0

    def _float(self, register):
        return struct.unpack('<f', struct.pack('<I', self.uc.reg_read(register) & 0xffffffff))[0]

    def _return_float(self, value):
        self.uc.reg_write(reg.UC_X86_REG_XMM0, struct.unpack('<I', struct.pack('<f', value))[0])

    def _instruction(self, uc, address, size, data):
        try:
            self.instructions += 1
            if address == self.image.base+0x84a4fb:
                uc.emu_stop()
                return
            if address in self.traps:
                name = self.traps[address]
                self.calls[name] = self.calls.get(name, 0)+1
                a = self._float(reg.UC_X86_REG_XMM0)
                if name == 'V_sincosf':
                    uc.mem_write(uc.reg_read(reg.UC_X86_REG_RDX), struct.pack('<f', math.sin(a)))
                    uc.mem_write(uc.reg_read(reg.UC_X86_REG_R8), struct.pack('<f', math.cos(a)))
                elif name == 'V_atan2f':
                    self._return_float(math.atan2(a, self._float(reg.UC_X86_REG_XMM1)))
                else:
                    self._return_float(math.pow(a, self._float(reg.UC_X86_REG_XMM1)))
                return
            io.require(address in self.allowed, 'Oracle reached unqualified instruction: '+hex(address-self.image.base))
            if address == self.image.base+0x84a45f:
                io.require(uc.reg_read(reg.UC_X86_REG_XMM0) == 0, 'Runtime-only zero-normalization fallback refused')
        except BaseException as error:
            self.error = error
            uc.emu_stop()

    def evaluate(self, samples, elapsed_seconds, *, doubled):
        io.require(type(doubled) is bool and type(elapsed_seconds) in (int, float)
                   and math.isfinite(elapsed_seconds) and 0 <= elapsed_seconds <= 100000,
                   'Explicit finite suffix time and scale flag required')
        io.require(1 <= len(samples) <= 129, 'Bounded actual recoil cache required')
        samples = [vector(row) for row in samples]
        seconds = f32(elapsed_seconds)
        index = math.trunc(f32(seconds*128))
        uc, heap, stack = self.uc, self.HEAP, self.STACK+0x10000
        uc.mem_write(self.STACK, bytes(0x40000))
        uc.mem_write(heap, bytes(0x10000))
        uc.mem_write(heap+0x20, struct.pack('<i4xQii', len(samples), heap+0x2000, len(samples), 0))
        uc.mem_write(heap+0x2000, b''.join(struct.pack('<3f', *row) for row in samples))
        frame = stack+0x100
        uc.mem_write(frame+0xe0, struct.pack('<Q', heap))
        uc.mem_write(stack+0x4c, struct.pack('<i', index))
        uc.mem_write(stack+0x38, struct.pack('<f', seconds))
        uc.mem_write(frame+0x118, bytes([int(doubled)]))
        for register in (reg.UC_X86_REG_RAX, reg.UC_X86_REG_RBX, reg.UC_X86_REG_RCX,
                         reg.UC_X86_REG_RDX, reg.UC_X86_REG_RDI):
            uc.reg_write(register, 0)
        uc.reg_write(reg.UC_X86_REG_RSP, stack)
        uc.reg_write(reg.UC_X86_REG_RBP, frame)
        uc.reg_write(reg.UC_X86_REG_RSI, heap+0x1000)
        uc.reg_write(reg.UC_X86_REG_R13, index+1)
        for register in range(reg.UC_X86_REG_XMM0, reg.UC_X86_REG_XMM15+1):
            uc.reg_write(register, 0)
        uc.reg_write(reg.UC_X86_REG_XMM10, struct.unpack('<I', struct.pack('<f', math.exp(-.0625)))[0])
        uc.reg_write(reg.UC_X86_REG_XMM14, struct.unpack('<I', struct.pack('<f', 1.))[0])
        uc.reg_write(reg.UC_X86_REG_MXCSR, 0x1f80)
        self.error, self.calls, self.instructions = None, {}, 0
        uc.emu_start(self.image.base+0x84a143, self.image.base+0x84a4fb, timeout=1000000, count=20000)
        if self.error:
            raise self.error
        io.require(uc.reg_read(reg.UC_X86_REG_RIP) == self.image.base+0x84a4fb, 'Complete bounded suffix execution required')
        result = list(struct.unpack('<3f', uc.mem_read(heap+0x1000, 12)))
        io.require(all(math.isfinite(v) for v in result), 'Finite emulated recoil output required')
        return dict(angle=result, sample_index=index, instruction_count=self.instructions,
                    substituted_math_calls=dict(self.calls), native_engine_calls=0,
                    game_dll_loaded=False, tier0_math_bit_exactness_claimed=False)
