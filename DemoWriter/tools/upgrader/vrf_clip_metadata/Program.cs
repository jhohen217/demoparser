using System.Buffers.Binary;
using System.Globalization;
using System.Runtime.CompilerServices;
using System.Runtime.Loader;
using System.Text;
using System.Text.Json;
using ValveKeyValue;
using ValveResourceFormat;
using ValveResourceFormat.ResourceTypes;

// Repeated little-endian length + one compiled clip; one bounded JSON line per
// response. EOF closes the owned helper. No resource or pose files are written.
if (args.Length != 1)
    throw new ArgumentException("usage: ClipMetadata VRF_LIBRARY_DIRECTORY");
var directory = Path.GetFullPath(args[0]);
AssemblyLoadContext.Default.Resolving += (_, name) =>
{
    var path = Path.Combine(directory, name.Name + ".dll");
    return File.Exists(path) ? AssemblyLoadContext.Default.LoadFromAssemblyPath(path) : null;
};
Run();

[MethodImpl(MethodImplOptions.NoInlining)]
static void Run()
{
    using var input = Console.OpenStandardInput();
    using var output = new StreamWriter(Console.OpenStandardOutput(), new UTF8Encoding(false))
        { AutoFlush = true };
    var header = new byte[4];
    for (var ordinal = 0; ; ordinal++)
    {
        var first = input.ReadByte();
        if (first < 0) return;
        header[0] = (byte)first;
        input.ReadExactly(header.AsSpan(1));
        var size = BinaryPrimitives.ReadUInt32LittleEndian(header);
        if (size == 0 || size > 16 * 1024 * 1024)
            throw new InvalidDataException("One bounded compiled clip required");
        var bytes = new byte[size];
        input.ReadExactly(bytes);
        using var memory = new MemoryStream(bytes, writable: false);
        using var resource = new Resource(ResourceType.NmClip);
        resource.Read(memory);
        if (resource.DataBlock is not BinaryKV3 data)
            throw new InvalidDataException("Clip DATA is not BinaryKV3");
        var wanted = new HashSet<string> { "m_skeleton", "m_nNumFrames", "m_flDuration",
            "m_syncTrack", "m_events", "m_bIsAdditive" };
        var metadata = data.Data.Root.Children.Where(pair => wanted.Contains(pair.Key))
            .ToDictionary(pair => pair.Key, pair => ConvertValue(pair.Value, 0));
        if (metadata.Count != wanted.Count)
            throw new InvalidDataException("Incomplete clip timing metadata");
        var line = JsonSerializer.Serialize(new { ordinal, metadata });
        if (Encoding.UTF8.GetByteCount(line) > 1024 * 1024)
            throw new InvalidDataException("Clip metadata exceeds response budget");
        output.WriteLine(line);
    }
}

static object? ConvertValue(KVObject value, int depth)
{
    if (depth > 32)
        throw new InvalidDataException("Clip event nesting exceeds budget");
    return value.ValueType switch
    {
        KVValueType.Collection => value.Children.ToDictionary(pair => pair.Key,
            pair => ConvertValue(pair.Value, depth + 1)),
        KVValueType.Array => value.Values.Select(child => ConvertValue(child, depth + 1)).ToArray(),
        KVValueType.Null => null,
        KVValueType.Boolean => (bool)value,
        KVValueType.String => (string)value,
        KVValueType.FloatingPoint => (float)value,
        KVValueType.FloatingPoint64 => (double)value,
        KVValueType.Int16 or KVValueType.Int32 or KVValueType.Int64 => value.ToInt64(CultureInfo.InvariantCulture),
        KVValueType.UInt16 or KVValueType.UInt32 or KVValueType.UInt64 => value.ToUInt64(CultureInfo.InvariantCulture),
        _ => throw new InvalidDataException("Unsupported clip metadata type: " + value.ValueType),
    };
}
