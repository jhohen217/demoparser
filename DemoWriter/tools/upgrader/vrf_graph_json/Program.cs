using System.Globalization;
using System.Reflection;
using System.Runtime.CompilerServices;
using System.Runtime.Loader;
using System.Text.Json;
using ValveKeyValue;
using ValveResourceFormat;
using ValveResourceFormat.ResourceTypes;

if (args.Length != 2)
{
    throw new ArgumentException("usage: GraphJson VRF_LIBRARY_DIRECTORY ONE_COMPILED_RESOURCE");
}
var directory = Path.GetFullPath(args[0]);
AssemblyLoadContext.Default.Resolving += (_, name) =>
{
    var path = Path.Combine(directory, name.Name + ".dll");
    return File.Exists(path) ? AssemblyLoadContext.Default.LoadFromAssemblyPath(path) : null;
};
Export(args[1]);

[MethodImpl(MethodImplOptions.NoInlining)]
static void Export(string path)
{
    var size = new FileInfo(path).Length;
    if (size <= 0 || size > 16 * 1024 * 1024)
    {
        throw new ArgumentException("One bounded compiled resource is required");
    }
    using var resource = new Resource();
    resource.Read(path);
    if (resource.DataBlock is not BinaryKV3 data)
    {
        throw new ArgumentException("The resource DATA block is not BinaryKV3");
    }
    Console.WriteLine(JsonSerializer.Serialize(ConvertValue(data.Data.Root, 0),
        new JsonSerializerOptions { WriteIndented = true }));
}

static object? ConvertValue(KVObject value, int depth)
{
    if (depth > 100)
    {
        throw new ArgumentException("Resource nesting exceeds the metadata export budget");
    }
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
        KVValueType.BinaryBlob => new { binary_base64 = Convert.ToBase64String(value.AsBlob()) },
        _ => throw new ArgumentException("Unsupported resource value type: " + value.ValueType),
    };
}
