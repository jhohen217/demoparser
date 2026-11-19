using System.Runtime.CompilerServices;
using System.Runtime.Loader;
using System.Security.Cryptography;
using System.Text.Json;

internal static class Program
{
    private static int Main(string[] args)
    {
        if (args.Length < 2)
        {
            Console.Error.WriteLine("Usage: ResourceBlockDump <existing-VRF-directory> <resource>...");
            return 2;
        }
        var directory = Path.GetFullPath(args[0]);
        AssemblyLoadContext.Default.Resolving += (_, name) =>
        {
            var path = Path.Combine(directory, name.Name + ".dll");
            return File.Exists(path) ? AssemblyLoadContext.Default.LoadFromAssemblyPath(path) : null;
        };
        foreach (var path in args.Skip(1))
        {
            Dump(Path.GetFullPath(path));
        }
        return 0;
    }

    [MethodImpl(MethodImplOptions.NoInlining)]
    private static void Dump(string path)
    {
        var input = File.ReadAllBytes(path);
        if (input.Length is <= 0 or > 16 * 1024 * 1024)
        {
            throw new InvalidDataException("Bounded compiled resource required");
        }
        using var resource = new ValveResourceFormat.Resource();
        resource.Read(path);
        var blocks = resource.Blocks.Where(block =>
            block.Type.ToString() is "DATA" or "CTRL" or "MDAT" or "PHYS" or "RERL").Select(block => new
            {
                type = block.Type.ToString(),
                text = block.ToString()
            }).ToArray();
        Console.WriteLine(JsonSerializer.Serialize(new
        {
            path,
            bytes = input.Length,
            sha256 = Convert.ToHexString(SHA256.HashData(input)),
            blocks
        }));
    }
}
