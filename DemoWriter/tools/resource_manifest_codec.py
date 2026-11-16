"""Bounded decoder/encoder for Source 2 CCompressedResourceManifest bytes.

The envelope and entry bitstream follow the pinned 14186 engine disassembly recorded
under reports/resource-audit-20260930/static-engine-14186.  The LZSS token format is
implemented from Valve's Source SDK 2013 tier1/lzss.cpp at commit
b8cfb12c0e083a2ef5b2f9f9b50f3902fa034474 (source SHA256
C0F262CA5EDEF5A899AC8E145CA770B23EF9EC29719E20176B11AF85E52BD149), with strict
input/output bounds.  This
module does not assume that SDK behavior is identical to CS2: consumers must validate
decoded counts/paths against real CS2 manifests before using rewritten bytes.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Mapping


MAX_MANIFEST_BYTES = 16 * 1024 * 1024
MAX_TABLE_COUNT = 0xFFFF
MAX_STRING_BYTES = 1 * 1024 * 1024
LZSS_MAGIC = b"LZSS"


class ManifestCodecError(ValueError):
    """Malformed manifest or unsupported transformation."""


class BitReader:
    def __init__(self, data: bytes):
        self.data = data
        self.bitpos = 0

    @property
    def remaining_bits(self) -> int:
        return len(self.data) * 8 - self.bitpos

    def read(self, count: int) -> int:
        if count < 0 or count > 32 or self.bitpos + count > len(self.data) * 8:
            raise ManifestCodecError("truncated bitstream")
        value = 0
        for bit in range(count):
            value |= ((self.data[self.bitpos >> 3] >> (self.bitpos & 7)) & 1) << bit
            self.bitpos += 1
        return value

    def read_bytes(self, count: int) -> bytes:
        if count < 0 or self.bitpos + count * 8 > len(self.data) * 8:
            raise ManifestCodecError("truncated byte sequence")
        return bytes(self.read(8) for _ in range(count))

    def read_c_string(self) -> str:
        value = bytearray()
        while len(value) < MAX_STRING_BYTES:
            byte = self.read(8)
            if byte == 0:
                try:
                    return value.decode("ascii")
                except UnicodeDecodeError as exc:
                    raise ManifestCodecError("manifest string is not ASCII") from exc
            value.append(byte)
        raise ManifestCodecError("manifest string exceeds size bound")


class BitWriter:
    def __init__(self):
        self.data = bytearray()
        self.bitpos = 0

    def write(self, value: int, count: int) -> None:
        if count < 0 or count > 32 or value < 0 or value >= (1 << count):
            raise ManifestCodecError(f"value {value} does not fit {count} bits")
        for bit in range(count):
            if self.bitpos % 8 == 0:
                self.data.append(0)
            self.data[self.bitpos >> 3] |= ((value >> bit) & 1) << (self.bitpos & 7)
            self.bitpos += 1

    def write_bytes(self, data: bytes) -> None:
        for byte in data:
            self.write(byte, 8)

    def write_c_string(self, value: str) -> None:
        try:
            encoded = value.encode("ascii")
        except UnicodeEncodeError as exc:
            raise ManifestCodecError("manifest strings must be ASCII") from exc
        if len(encoded) > MAX_STRING_BYTES or b"\0" in encoded:
            raise ManifestCodecError("manifest string is too long or contains NUL")
        self.write_bytes(encoded + b"\0")

    def finish(self) -> bytes:
        return bytes(self.data)


def _index_width(count: int) -> int:
    if count < 0 or count > MAX_TABLE_COUNT:
        raise ManifestCodecError("table count out of range")
    return max(1, (count - 1).bit_length())


def _copy_lzss(source: bytes, expected_size: int) -> bytes:
    """Decode Valve LZSS tokens, validating every read, reference and output bound."""
    if len(source) < 10 or source[:4] != LZSS_MAGIC:
        raise ManifestCodecError("compressed manifest payload lacks LZSS header")
    declared_size = int.from_bytes(source[4:8], "little")
    if declared_size != expected_size or declared_size > MAX_MANIFEST_BYTES:
        raise ManifestCodecError("LZSS declared size does not match bounded output size")

    src = 8
    output = bytearray()
    command = 0
    command_slot = 0
    terminated = False

    def take() -> int:
        nonlocal src
        if src >= len(source):
            raise ManifestCodecError("truncated LZSS input")
        value = source[src]
        src += 1
        return value

    while not terminated:
        if command_slot == 0:
            command = take()
        command_slot = (command_slot + 1) & 7
        if command & 1:
            pos_hi = take()
            pos_len = take()
            distance_minus_one = (pos_hi << 4) | (pos_len >> 4)
            count = (pos_len & 0x0F) + 1
            if count == 1:
                terminated = True
                break
            if distance_minus_one >= len(output):
                raise ManifestCodecError("LZSS back-reference precedes output start")
            if len(output) + count > declared_size:
                raise ManifestCodecError("LZSS output exceeds declared size")
            # Deliberately copy one byte at a time: overlapping LZ references are valid.
            for _ in range(count):
                output.append(output[-distance_minus_one - 1])
        else:
            if len(output) + 1 > declared_size:
                raise ManifestCodecError("LZSS output exceeds declared size")
            output.append(take())
        command >>= 1

    if not terminated:
        raise ManifestCodecError("LZSS terminator missing")
    if src != len(source):
        raise ManifestCodecError("bytes remain after LZSS terminator")
    if len(output) != declared_size:
        raise ManifestCodecError("LZSS decoded length differs from declared size")
    return bytes(output)


@dataclass(frozen=True)
class ResourceEntry:
    directory_index: int
    basename: str
    extension_index: int


@dataclass
class ResourceManifest:
    extensions: list[str]
    directories: list[str]
    entries: list[ResourceEntry]
    compressed: bool
    declared_payload_bytes: int
    original_bytes: bytes
    source_body: bytes
    trailing_body_bits: int = 0
    trailing_body_value: int = 0
    envelope_padding_bits: int = 0
    envelope_padding_value: int = 0

    def paths(self) -> list[str]:
        out = []
        for entry in self.entries:
            try:
                directory = self.directories[entry.directory_index]
                extension = self.extensions[entry.extension_index]
            except IndexError as exc:
                raise ManifestCodecError("resource index outside string table") from exc
            out.append(directory + entry.basename + "." + extension)
        return out

    def encode_body(self) -> bytes:
        counts = (len(self.extensions), len(self.directories), len(self.entries))
        if any(count > MAX_TABLE_COUNT for count in counts):
            raise ManifestCodecError("manifest table exceeds u16 count")
        ext_width = _index_width(len(self.extensions))
        dir_width = _index_width(len(self.directories))
        writer = BitWriter()
        for count in counts:
            writer.write(count, 16)
        for item in self.extensions:
            writer.write_c_string(item)
        for item in self.directories:
            writer.write_c_string(item)
        for entry in self.entries:
            if entry.directory_index >= len(self.directories):
                raise ManifestCodecError("directory index outside table")
            if entry.extension_index >= len(self.extensions):
                raise ManifestCodecError("extension index outside table")
            writer.write(entry.directory_index, dir_width)
            writer.write_c_string(entry.basename)
            writer.write(entry.extension_index, ext_width)
        # A decoded body has at most seven unread bits when the resource table ends in a
        # byte. Recompute that alignment after edits: carrying the source padding width
        # forward can create a second partial byte when a changed record shifts the bit
        # cursor. Reuse source padding bits only when the new alignment is identical.
        if self.trailing_body_bits > 7:
            raise ManifestCodecError("refusing to rewrite manifest with more than byte-padding trailing bits")
        padding_bits = (-writer.bitpos) & 7
        if padding_bits:
            padding_value = (
                self.trailing_body_value
                if self.trailing_body_bits == padding_bits
                else 0
            )
            writer.write(padding_value, padding_bits)
        body = writer.finish()
        if len(body) > MAX_MANIFEST_BYTES:
            raise ManifestCodecError("encoded manifest body exceeds size bound")
        return body

    def encode_uncompressed(self) -> bytes:
        """Emit a raw envelope for changed data; untouched blobs should be passed through."""
        body = self.encode_body()
        if len(body) > 0xFFFFFF:
            raise ManifestCodecError("manifest body does not fit envelope length field")
        writer = BitWriter()
        writer.write(0, 1)
        writer.write(len(body), 24)
        writer.write_bytes(body)
        return writer.finish()

    def replace_paths(self, replacements: Mapping[str, str]) -> None:
        """Replace canonical paths, appending dictionary entries only when necessary."""
        current = self.paths()
        unknown = set(replacements) - set(current)
        if unknown:
            raise ManifestCodecError("replacement source path does not exist in manifest")
        split_targets = {source: split_canonical_path(target) for source, target in replacements.items()}
        extensions = list(self.extensions)
        directories = list(self.directories)
        rebuilt: list[ResourceEntry] = []
        for entry, original_path in zip(self.entries, current):
            target = replacements.get(original_path)
            if target is None or target == original_path:
                # Retain untouched indices verbatim. Source manifests use both
                # "directory" + "/basename" and "directory/" + "basename" encodings.
                rebuilt.append(entry)
                continue
            directory, basename, extension = split_targets[original_path]
            dir_index = _find_directory_encoding(directories, directory, entry.directory_index)
            if dir_index is None:
                dir_index = len(directories)
                directories.append(directory)
            else:
                directory_text = directories[dir_index]
                if directory_text == directory[:-1]:
                    basename = "/" + basename
            ext_index = _find_value(extensions, extension, entry.extension_index)
            if ext_index is None:
                ext_index = len(extensions)
                extensions.append(extension)
            rebuilt.append(ResourceEntry(dir_index, basename, ext_index))
        # Commit only after every replacement validates and every entry is rebuilt.
        self.directories = directories
        self.extensions = extensions
        self.entries = rebuilt


def _find_value(values: list[str], wanted: str, preferred_index: int) -> int | None:
    if 0 <= preferred_index < len(values) and values[preferred_index] == wanted:
        return preferred_index
    return next((index for index, value in enumerate(values) if value == wanted), None)


def _find_directory_encoding(values: list[str], slash_directory: str, preferred_index: int) -> int | None:
    """Find an existing dictionary form that composes to this canonical directory."""
    if 0 <= preferred_index < len(values) and values[preferred_index] in (slash_directory, slash_directory[:-1]):
        return preferred_index
    for index, value in enumerate(values):
        if value in (slash_directory, slash_directory[:-1]):
            return index
    return None


def split_canonical_path(path: str) -> tuple[str, str, str]:
    """Split only already-canonical resource paths; do not emulate Valve normalization."""
    if not path or path.startswith("/") or "\\" in path or path != path.lower():
        raise ManifestCodecError("resource path must be relative, lowercase, and slash-normalized")
    if "//" in path or ":" in path or any(part in ("", ".", "..") for part in path.split("/")[:-1]):
        raise ManifestCodecError("resource path is not canonical")
    directory, slash, filename = path.rpartition("/")
    directory = directory + slash if slash else ""
    basename, dot, extension = filename.rpartition(".")
    if not dot or not basename or not extension:
        raise ManifestCodecError("resource path lacks a non-empty basename or extension")
    if any(ch in basename + extension for ch in "\\:\0"):
        raise ManifestCodecError("resource path contains a forbidden character")
    return directory, basename, extension


def decode_manifest(data: bytes) -> ResourceManifest:
    if not data or len(data) > MAX_MANIFEST_BYTES:
        raise ManifestCodecError("manifest envelope is empty or exceeds size bound")
    reader = BitReader(data)
    compressed = bool(reader.read(1))
    payload_size = reader.read(24)
    expected_total = (25 + payload_size * 8 + 7) // 8
    if expected_total != len(data):
        raise ManifestCodecError("manifest envelope length does not match its 24-bit byte count")
    payload = reader.read_bytes(payload_size)
    padding_bits = reader.remaining_bits
    padding_value = reader.read(padding_bits) if padding_bits else 0  # ignored by the engine reader
    body = _copy_lzss(payload, _lzss_actual_size(payload)) if compressed else payload

    body_reader = BitReader(body)
    ext_count = body_reader.read(16)
    dir_count = body_reader.read(16)
    resource_count = body_reader.read(16)
    if max(ext_count, dir_count, resource_count) > MAX_TABLE_COUNT:
        raise ManifestCodecError("manifest count exceeds u16 limit")
    if resource_count and (not ext_count or not dir_count):
        raise ManifestCodecError("resource records require extension and directory tables")
    extensions = [body_reader.read_c_string() for _ in range(ext_count)]
    directories = [body_reader.read_c_string() for _ in range(dir_count)]
    ext_width = _index_width(ext_count)
    dir_width = _index_width(dir_count)
    entries: list[ResourceEntry] = []
    for _ in range(resource_count):
        directory_index = body_reader.read(dir_width)
        basename = body_reader.read_c_string()
        extension_index = body_reader.read(ext_width)
        if directory_index >= dir_count or extension_index >= ext_count:
            raise ManifestCodecError("resource record refers to a missing dictionary item")
        entries.append(ResourceEntry(directory_index, basename, extension_index))
    # Capture the opaque final partial byte so a modified body does not silently normalize it.
    trailing_body_bits = body_reader.remaining_bits
    trailing_body_value = body_reader.read(trailing_body_bits) if trailing_body_bits else 0
    return ResourceManifest(
        extensions=extensions,
        directories=directories,
        entries=entries,
        compressed=compressed,
        declared_payload_bytes=payload_size,
        original_bytes=bytes(data),
        source_body=body,
        trailing_body_bits=trailing_body_bits,
        trailing_body_value=trailing_body_value,
        envelope_padding_bits=padding_bits,
        envelope_padding_value=padding_value,
    )


def _lzss_actual_size(payload: bytes) -> int:
    if len(payload) < 8 or payload[:4] != LZSS_MAGIC:
        raise ManifestCodecError("compressed payload has invalid LZSS magic/header")
    size = int.from_bytes(payload[4:8], "little")
    if size > MAX_MANIFEST_BYTES:
        raise ManifestCodecError("LZSS actual size exceeds size bound")
    return size


def encode_manifest_raw(body: bytes) -> bytes:
    """Wrap a decoded body using the engine's supported uncompressed envelope branch."""
    if len(body) > 0xFFFFFF:
        raise ManifestCodecError("manifest body does not fit envelope length field")
    writer = BitWriter()
    writer.write(0, 1)
    writer.write(len(body), 24)
    writer.write_bytes(body)
    return writer.finish()


def passthrough_if_unchanged(manifest: ResourceManifest, replacement_paths: Mapping[str, str]) -> bytes:
    """Preserve exact compressed input if the caller makes no semantic change."""
    if not replacement_paths:
        return manifest.original_bytes
    before = manifest.paths()
    manifest.replace_paths(replacement_paths)
    expected = [replacement_paths.get(path, path) for path in before]
    encoded = manifest.encode_uncompressed()
    decoded = decode_manifest(encoded)
    if decoded.trailing_body_bits > 7:
        raise ManifestCodecError("encoded manifest did not produce bounded byte padding")
    if decoded.paths() != expected:
        raise ManifestCodecError("encoded manifest paths differ from requested replacement")
    return encoded
