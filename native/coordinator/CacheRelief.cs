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

    internal static int Run(string mode)
    {
        using var user = WindowsIdentity.GetCurrent();
        if (new WindowsPrincipal(user).IsInRole(WindowsBuiltInRole.Administrator)) return 2;
        var worker = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
            @"AWAC\MemoryPressure\Invoke-AwacMemoryRelief.ps1");
        if (!File.Exists(worker)) return 3;
        var memory = new MemoryStatus { Length = (uint)Marshal.SizeOf<MemoryStatus>() };
        if (!GlobalMemoryStatusEx(ref memory)) return 4;
        // The existing worker measures pressure again and owns disk, cooldown and idle-cache safeguards.
        if (mode != "--cache-check" && memory.Available >= (5UL << 30)) return 0;
        var start = new ProcessStartInfo(@"C:\Program Files\PowerShell\7\pwsh.exe")
        {
            UseShellExecute = false, CreateNoWindow = true,
            ArgumentList = { "-NoLogo", "-NoProfile", "-NonInteractive", "-File", worker }
        };
        if (mode == "--cache-demand") start.ArgumentList.Add("-OnDemand");
        if (mode == "--cache-check") start.ArgumentList.Add("-Inspect");
        using var process = Process.Start(start)!;
        process.WaitForExit();
        return process.ExitCode;
    }
}
