"""Lossless codec for current CS2 m_networkAnimTiming (client 2000943).

Widths come from the installed client's deserializer at RVA 0x12f4e90,
record reader 0x12f5570, time-pair reader 0x12f5b30 and UNorm16 reader
0x706750. Weapon services reads the vector at offset 0x15c0, copies it at
0x12f4ad0, then invokes this decoder. All bits are least-significant first.

Keys and the u8 time code remain uninterpreted. This codec does not authorize
copying another player's timing or derive a production animation schedule.
"""


class Bits:
    def __init__(self, data):
        self.value = int.from_bytes(data, 'little')
        self.length = len(data) * 8
        self.at = 0

    def read(self, width):
        if self.at + width > self.length:
            raise ValueError('Truncated network animation timing')
        result = (self.value >> self.at) & ((1 << width) - 1)
        self.at += width
        return result


class Output:
    def __init__(self):
        self.value = self.at = 0

    def write(self, value, width):
        if type(value) is not int or not 0 <= value < 1 << width:
            raise ValueError('Timing field exceeds its native bit width')
        self.value |= value << self.at
        self.at += width


def decode(data):
    if type(data) is not bytes or not 8 <= len(data) <= 1024:
        raise ValueError('Bounded nonempty native timing vector required')
    bits = Bits(data)
    budget = [0]

    def time():
        return dict(code_u8=bits.read(8), fraction_u16=bits.read(16))

    def node(depth):
        budget[0] += 1
        if depth > 16 or budget[0] > 256:
            raise ValueError('Timing tree exceeds the bounded decoding budget')
        result = dict(a=time(), b=time(), records=[], children=[])
        for _ in range(bits.read(8)):
            record = dict(key=bits.read(16), tracks=[])
            for _ in range(bits.read(7)):
                record['tracks'].append(dict(key=bits.read(5), a=time(), b=time()))
            result['records'].append(record)
        for _ in range(bits.read(8)):
            key = bits.read(16)
            result['children'].append(dict(key=key, node=node(depth + 1)))
        return result

    root = node(0)
    consumed = bits.at
    # The native parser returns after the tree. Preserve every remaining bit
    # explicitly; no assumed byte/word alignment or discarded suffix.
    padding = bits.length - consumed
    return dict(root=root, consumed_bits=consumed, padding_bits=padding,
                padding_value=bits.read(padding), byte_count=len(data))


def encode(document):
    output = Output()
    budget = [0]

    def time(value):
        output.write(value['code_u8'], 8)
        output.write(value['fraction_u16'], 16)

    def node(value, depth):
        budget[0] += 1
        if depth > 16 or budget[0] > 256:
            raise ValueError('Timing tree exceeds the bounded encoding budget')
        time(value['a'])
        time(value['b'])
        output.write(len(value['records']), 8)
        for record in value['records']:
            output.write(record['key'], 16)
            output.write(len(record['tracks']), 7)
            for track in record['tracks']:
                output.write(track['key'], 5)
                time(track['a'])
                time(track['b'])
        output.write(len(value['children']), 8)
        for child in value['children']:
            output.write(child['key'], 16)
            node(child['node'], depth + 1)

    node(document['root'], 0)
    if output.at != document['consumed_bits']:
        raise ValueError('Timing structure no longer matches its declared extent')
    padding = document['padding_bits']
    count = document['byte_count']
    if type(count) is not int or not 8 <= count <= 1024 or type(padding) is not int or padding < 0:
        raise ValueError('Bounded declared vector and suffix required')
    if output.at + padding != count * 8:
        raise ValueError('Timing suffix does not account for the complete vector')
    output.write(document['padding_value'], padding)
    return output.value.to_bytes(count, 'little')
