using System;
using System.Diagnostics;
using System.IO;
using System.Reflection;

[assembly: AssemblyTitle("HLV Home Link health check")]
[assembly: AssemblyProduct("HomeLab Visualiser")]

static class HomeLinkCheck
{
    static int Main(string[] args)
    {
        if (args.Length != 0 && (args.Length != 1 || args[0] != "--check")) return 2;
        var folder = AppDomain.CurrentDomain.BaseDirectory;
        var start = new ProcessStartInfo(
            Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles), @"PowerShell\7\pwsh.exe"))
        {
            WorkingDirectory = folder,
            UseShellExecute = false,
            CreateNoWindow = true,
            Arguments = "-NoProfile -NonInteractive -File .\\Watch-HomeLink.ps1" + (args.Length == 1 ? " -Check" : "")
        };
        try
        {
            using (var process = Process.Start(start))
            {
                process.WaitForExit();
                return process.ExitCode;
            }
        }
        catch (System.ComponentModel.Win32Exception) { return 3; }
    }
}
