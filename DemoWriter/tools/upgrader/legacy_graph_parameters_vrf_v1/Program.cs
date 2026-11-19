using System.Globalization;
using System.Runtime.CompilerServices;
using System.Runtime.Loader;
using System.Text.Json;
using ValveKeyValue;
using ValveResourceFormat;
using ValveResourceFormat.ResourceTypes;

if (args.Length != 2)
    throw new ArgumentException("usage: LegacyGraphParameters VRF_LIBRARY_DIRECTORY COMPILED_PLAYER_GRAPH");
var directory = Path.GetFullPath(args[0]);
AssemblyLoadContext.Default.Resolving += (_, name) =>
{
    var path = Path.Combine(directory, name.Name + ".dll");
    return File.Exists(path) ? AssemblyLoadContext.Default.LoadFromAssemblyPath(path) : null;
};
Export(Path.GetFullPath(args[1]));

[MethodImpl(MethodImplOptions.NoInlining)]
static void Export(string path)
{
    if (new FileInfo(path).Length is <= 0 or > 1024 * 1024)
        throw new ArgumentException("One bounded legacy player graph required");
    using var resource = new Resource();
    resource.Read(path);
    if (resource.DataBlock is not BinaryKV3 data)
        throw new ArgumentException("BinaryKV3 DATA required");
    var root = data.Data.Root;
    if ((string)root["_class"] != "CAnimGraphModelBinding")
        throw new ArgumentException("Legacy model binding required");
    // Full graphs include motion databases with infinity bounds and many MB
    // of irrelevant nodes. Export the complete parameter manager directly.
    var manager = root["m_pSharedData"]["m_pParamListUpdater"];
    if ((string)manager["_class"] != "CAnimParameterManagerUpdater")
        throw new ArgumentException("Exact parameter-manager object required");
    Console.WriteLine(JsonSerializer.Serialize(ConvertValue(manager, 0),
        new JsonSerializerOptions { WriteIndented = true }));
}

static object? ConvertValue(KVObject value, int depth)
{
    if (depth > 32) throw new ArgumentException("Parameter metadata nesting limit exceeded");
    return value.ValueType switch
    {
        KVValueType.Collection => value.Children.ToDictionary(pair => pair.Key, pair => ConvertValue(pair.Value, depth + 1)),
        KVValueType.Array => value.Values.Select(child => ConvertValue(child, depth + 1)).ToArray(),
        KVValueType.Null => null,
        KVValueType.Boolean => (bool)value,
        KVValueType.String => (string)value,
        KVValueType.FloatingPoint => (float)value,
        KVValueType.FloatingPoint64 => (double)value,
        KVValueType.Int16 or KVValueType.Int32 or KVValueType.Int64 => value.ToInt64(CultureInfo.InvariantCulture),
        KVValueType.UInt16 or KVValueType.UInt32 or KVValueType.UInt64 => value.ToUInt64(CultureInfo.InvariantCulture),
        _ => throw new ArgumentException("Unsupported parameter value type: " + value.ValueType),
    };
}
