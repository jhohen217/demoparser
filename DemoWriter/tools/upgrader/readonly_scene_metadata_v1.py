"""Pure bounded scene readers; caller validates the current owned process.

The model cache offsets are candidates checked against live model metadata.
No build profile, process opening, engine calls or memory writes occur here.
"""
import hashlib
import struct


def require(ok, message):
    if not ok:
        raise ValueError(message)


def read(memory, address, size):
    require(type(address) is int and 0x10000 <= address <= 0x7fffffffffff-size and
            type(size) is int and 1 <= size <= 32768, 'Bounded readonly range')
    raw = memory.read_bytes(address, size)
    require(type(raw) is bytes and len(raw) == size, 'Short readonly metadata read')
    return raw


def number(memory, address, fmt):
    return struct.unpack('<'+fmt, read(memory, address, struct.calcsize('<'+fmt)))[0]


def pointer(memory, address, alignment=8, field='object pointer'):
    require(alignment in (1, 2, 4, 8), 'Unsupported pointer alignment')
    value = number(memory, address, 'Q')
    require(0x10000 <= value <= 0x7fffffffffff and value % alignment == 0,
            f'Invalid metadata pointer field={field} slot={address:#x} value={value:#x}')
    return value


def string(memory, address, limit=255):
    raw = bytearray()
    for index in range(limit+1):
        char = read(memory, address+index, 1)
        if char == b'\0':
            return raw.decode('ascii')
        require(32 <= char[0] <= 126, 'Non-ASCII model/bone name')
        raw.extend(char)
    raise ValueError('Bounded metadata string exceeded')


def resolve(memory, chunks, handle):
    require(type(handle) is int and 0 < handle < 0xfffffffe, 'Actual full generation handle required')
    index = handle & 0x7fff
    record = pointer(memory, chunks+8*(index//512))+112*(index%512)
    entity = pointer(memory, record)
    require(number(memory, record+16, 'I') == handle and pointer(memory, entity+16) == record,
            'Entity generation/backlink differs')
    return entity, record


def bone_order(memory, scene):
    def header():
        binding = pointer(memory, scene+0x1e0)
        model = pointer(memory, binding)
        count = number(memory, model+0x178, 'i')
        require(1 <= count <= 256 and number(memory, scene+0x1d4, 'H') == count,
                'Model/scene bone count differs')
        return (binding, model, count, pointer(memory, model+0x168),
                pointer(memory, model+0x180, 2, 'bone parents array'),
                pointer(memory, scene+0x1e8, 1, 'model name char*'))
    first = header()
    binding, model, count, names_ptr, parents_ptr, model_name_ptr = first
    names = [string(memory, pointer(memory, names_ptr+8*i, 1, f'bone name index={i}'), 126) for i in range(count)]
    parents = [number(memory, parents_ptr+2*i, 'h') for i in range(count)]
    require(len(set(names)) == count and all(names), 'Missing/duplicate bone names')
    for index in range(count):
        seen = set(); at = index
        while at != -1:
            require(-1 <= at < count and at not in seen, 'Bone hierarchy invalid/cyclic')
            seen.add(at); at = parents[at]
    model_name = string(memory, model_name_ptr)
    require(model_name.endswith('.vmdl'), 'Actual model name required')
    require(header() == first, 'Model header changed across metadata')
    order = ''.join(f'{i}\t{name}\t{parents[i]}\n' for i, name in enumerate(names))
    return dict(model_binding=binding, model_object=model, model_name=model_name, bone_count=count,
                names=names, parents=parents, bone_order_sha256=hashlib.sha256(order.encode()).hexdigest().upper())
