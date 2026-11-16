"""Read sequential legacy game events, retaining wire order and named values."""
import struct
import cramjam
from restore_probe import fields, frames, messages


def read_events(path):
    def values(data, number):
        return [v for n, _, v, _ in fields(data) if n == number]

    dictionary, result = {}, []
    for frame_index, (_, cmd, tick, payload, _) in enumerate(frames(path.read_bytes())):
        if cmd & ~64 not in (7, 8):
            continue
        data = bytes(cramjam.snappy.decompress_raw(payload)) if cmd & 64 else payload
        for stream in values(data, 3):
            for message_index, (kind, body, _, _) in enumerate(messages(stream)):
                if kind == 205:
                    for desc in values(body, 1):
                        dictionary[values(desc, 1)[0]] = (
                            values(desc, 2)[0].decode(),
                            [values(k, 2)[0].decode() for k in values(desc, 3)])
                elif kind == 207:
                    event_id = values(body, 2)[0]
                    if event_id not in dictionary:
                        raise ValueError(f"No dictionary for event {event_id}")
                    name, names = dictionary[event_id]
                    keys = {}
                    for label, key in zip(names, values(body, 3)):
                        for n, _, value, _ in fields(key):
                            if n == 1:
                                continue
                            if n == 2:
                                value = value.decode()
                            elif n == 3:
                                value = struct.unpack("<f", value)[0]
                            elif n == 7:
                                value = bool(value)
                            elif n in (4, 5, 6) and value >= 1 << 63:
                                value -= 1 << 64
                            keys[label] = value
                    result.append({"tick": tick, "name": name, "keys": keys,
                                   "frame_index": frame_index, "message_index": message_index})
    return result
