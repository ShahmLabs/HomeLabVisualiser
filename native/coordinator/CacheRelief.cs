using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Security.Principal;

static class CacheRelief
{
    [StructLayout(LayoutKind.Sequential)]
    struct MemoryStatus
    {
        public uint Length, Load;
        public ulong Physical, Available, PageFile, AvailablePageFile, Virtual, AvailableVirtual, Extended;
    }

    [DllImport("kernel32.dll", SetLastError = true)]
    static extern bool GlobalMemoryStatusEx(ref MemoryStatus status);

    internal static ulong? AvailableBytes()
    {
        var memory = new MemoryStatus { Length = (uint)Marshal.SizeOf<MemoryStatus>() };
        return GlobalMemoryStatusEx(ref memory) ? memory.Available : null;
    }

    internal static int Run(string mode)
    {
        using var user = WindowsIdentity.GetCurrent();
        if (new WindowsPrincipal(user).IsInRole(WindowsBuiltInRole.Administrator)) return 2;
        if (mode == "--docker-cache")
        {
            var script = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                @"HomelabVisualizer\DockerCache-D1EC1F4AD8D0.ps1");
            if (!File.Exists(script)) return 3;
            var machines = Process.GetProcessesByName("vmmemWSL");
            try
            {
                if (!machines.Any(vm => vm.WorkingSet64 >= (6L << 30))) return 0;
            }
            finally { foreach (var vm in machines) vm.Dispose(); }
            return Launch(script, "-Run");
        }
        var worker = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
            @"AWAC\MemoryPressure\Invoke-AwacMemoryRelief.ps1");
        if (!File.Exists(worker)) return 3;
        if (AvailableBytes() is not ulong available) return 4;
        // The existing worker measures pressure again and owns disk, cooldown and idle-cache safeguards.
        if (mode != "--cache-check" && available >= (5UL << 30)) return 0;
        return Launch(worker, mode == "--cache-demand" ? "-OnDemand" : mode == "--cache-check" ? "-Inspect" : null);
    }

    static int Launch(string worker, string? argument)
    {
        var start = new ProcessStartInfo(@"C:\Program Files\PowerShell\7\pwsh.exe")
        {
            UseShellExecute = false, CreateNoWindow = true,
            ArgumentList = { "-NoLogo", "-NoProfile", "-NonInteractive", "-File", worker }
        };
        if (argument != null) start.ArgumentList.Add(argument);
        using var process = Process.Start(start)!;
        process.WaitForExit();
        return process.ExitCode;
    }
}
