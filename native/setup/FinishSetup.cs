// Embed HLV.zip, Install-KumaMonitor.ps1, KumaSync.py, HLV.TaskHost.exe, GpuPolicy.py, Update-WudHost.ps1 and InstallTaskHost.ps1 by file name.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.IO.Compression;
using System.Reflection;
using System.Security.Principal;
using System.Windows.Forms;

static class FinishSetup
{
    const string ApplicationRoot = @"C:\Program Files\HomeLab\HomeLabVisualiser\Application";
    const string Release = "release-183EF01BC213A276";
    const string Title = "HomeLab setup";

    static Stream Bundle(string file)
    {
        return Assembly.GetExecutingAssembly().GetManifestResourceStream(file);
    }

    static void Run(string directory, string script, string options)
    {
        var start = new ProcessStartInfo(@"C:\Program Files\PowerShell\7\pwsh.exe") {
            UseShellExecute = false, CreateNoWindow = true, WorkingDirectory = directory,
            Arguments = "-NoProfile -NonInteractive -File \"" + Path.Combine(directory, script) + "\" " + options,
            RedirectStandardError = true, RedirectStandardOutput = true
        };
        start.EnvironmentVariables["PATH"] = @"C:\Program Files\Python313;C:\Program Files\PowerShell\7;C:\Windows\System32;C:\Windows";
        if (options == "-Start") {
            start.WorkingDirectory = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "HomelabVisualizer");
            start.EnvironmentVariables["PATH"] += ";" + Environment.GetEnvironmentVariable("PATH");
        }
        using (var process = Process.Start(start)) {
            var error = process.StandardError.ReadToEndAsync();
            var output = process.StandardOutput.ReadToEndAsync();
            process.WaitForExit();
            if (process.ExitCode != 0) throw new InvalidOperationException(script + " " + options + Environment.NewLine + error.Result);
            output.Wait();
        }
    }

    static void Publish(string folder)
    {
        if (!Directory.Exists(Path.Combine(ApplicationRoot, Release))) Run(folder, "Install.ps1", "-PublishOnly");
        if (!Directory.Exists(Path.Combine(ApplicationRoot, Release))) throw new IOException("Unexpected HLV release name.");
        Run(folder, "Install-KumaMonitor.ps1", "");
    }

    static string MeasureStorage(string path)
    {
        long bytes = 0, files = 0, links = 0, unreadable = 0;
        var pending = new Stack<DirectoryInfo>();
        var root = new DirectoryInfo(path);
        var parents = new Stack<DirectoryInfo>();
        for (var dir = root; dir != null; dir = dir.Parent) parents.Push(dir);
        foreach (var dir in parents) {
            if (!dir.Exists) return path + ",0,0,0,1,Unavailable";
            if ((dir.Attributes & FileAttributes.ReparsePoint) != 0) return path + ",0,0,1,0,SkippedLink";
        }
        pending.Push(root);
        while (pending.Count != 0) {
            var dir = pending.Pop();
            try {
                foreach (var item in dir.EnumerateFileSystemInfos()) {
                    if ((item.Attributes & FileAttributes.ReparsePoint) != 0) links++;
                    else if (item is DirectoryInfo) pending.Push((DirectoryInfo)item);
                    else { bytes += ((FileInfo)item).Length; files++; }
                }
            } catch (IOException) { unreadable++; }
              catch (UnauthorizedAccessException) { unreadable++; }
        }
        return String.Join(",", path, files, bytes, links, unreadable, unreadable + links == 0 ? "Counted" : "Partial");
    }

    static void AuditStorage(string folder)
    {
        const string report = @"C:\Program Files\HomeLab\Maintenance\ProtectedStorage.csv";
        string draft = Path.Combine(folder, "ProtectedStorage.csv");
        using (var writer = new StreamWriter(draft)) {
            writer.WriteLine("Folder,Files,LogicalBytes,SkippedLinks,ReadErrors,Status");
            foreach (var path in new[] {
                @"D:\Docker\Compose\wud\Backups\DiscordFormat-20261109-020250",
                @"D:\Docker\Maintenance\AWAC-Activation-Review-20261130-003815-548",
                @"D:\Docker\Maintenance\AWAC-Backend-20261129-155319-415",
                @"D:\Docker\Maintenance\AWAC-Backend-Review-20261130-001414-325",
                @"D:\Docker\Maintenance\AWAC-Docker-20261129-022252-666\candidate",
                @"D:\Docker\Maintenance\AWAC-Docker-20261129-022252-666\original",
                @"D:\Docker\Maintenance\AWAC-Isolation-20261129-025144-699\candidate",
                @"D:\Docker\Maintenance\AWAC-Isolation-20261129-025144-699\original",
                @"D:\Docker\Maintenance\AWAC-MemoryObserver",
                @"D:\Docker\Maintenance\AWAC-Nextcloud-20261129-135846-442",
                @"D:\Docker\Maintenance\AWAC-Runtime-Preparation-20261129-151204-766",
                @"D:\Docker\Maintenance\AWAC-WorkerHooks-20261129-024826-307",
                @"D:\Docker\Maintenance\AWAC-Workers-20261129-024047-810",
                @"D:\Docker\Maintenance\Kuma-Collectors\WhisperSubs",
                @"D:\Docker\Maintenance\Notification-ServiceAPI\Monitors"
            }) writer.WriteLine(MeasureStorage(path));
        }
        if (File.Exists(report)) File.Replace(draft, report, null);
        else File.Move(draft, report);
    }

    static void Activate(string folder)
    {
        string session = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                                      "HomelabVisualizer", "session.json");
        if (File.Exists(session)) Run(folder, "Configure.ps1", "-Stop");
        try { Run(folder, "Install.ps1", ""); }
        finally { Run(folder, "Configure.ps1", "-Start"); }
    }

    [STAThread]
    static int Main(string[] args)
    {
        bool check = args.Length == 1 && args[0] == "--check";
        bool monitorOnly = args.Length == 1 && args[0] == "--repair-monitor";
        bool publish = args.Length == 1 && args[0] == "--publish";
        var principal = new WindowsPrincipal(WindowsIdentity.GetCurrent());
        bool admin = principal.IsInRole(WindowsBuiltInRole.Administrator);
        if (admin != (publish || monitorOnly) || args.Length > 0 && !publish && !check && !monitorOnly) return 2;
        string folder = Path.Combine(admin ? ApplicationRoot : Path.GetTempPath(), "hlv-" + Guid.NewGuid().ToString("N"));
        try {
            Directory.CreateDirectory(folder);
            using (var zip = new ZipArchive(Bundle("HLV.zip"))) {
                foreach (var item in zip.Entries) {
                    if (Path.GetFileName(item.FullName) != item.FullName) throw new IOException("Invalid package entry");
                    item.ExtractToFile(Path.Combine(folder, item.Name));
                }
            }
            foreach (var file in new[] { "Install-KumaMonitor.ps1", "KumaSync.py", "HLV.TaskHost.exe", "InstallTaskHost.ps1", "Update-WudHost.ps1", "GpuPolicy.py",
                                         "Assistant.Router.exe", "HomeLink.Gateway.exe", "HLV.Coordinator.exe",
                                         "HLV.Coordinator.dll", "HLV.Coordinator.deps.json", "HLV.Coordinator.runtimeconfig.json" }) {
                using (var dst = new FileStream(Path.Combine(folder, file), FileMode.CreateNew))
                using (var src = Bundle(file)) src.CopyTo(dst);
            }
            Run(folder, "Install-KumaMonitor.ps1", "-Check");
            if (monitorOnly) {
                Run(folder, "Install-KumaMonitor.ps1", "");
                return 0;
            }
            Run(folder, "InstallTaskHost.ps1", "-Check");
            bool wudMigrated = File.Exists(@"C:\Program Files\HomeLab\Maintenance\WUD-before-host-pressure\PackageHashes.json");
            if (publish) {
                Publish(folder);
                Run(folder, "InstallTaskHost.ps1", "");
                try { AuditStorage(folder); }
                catch (Exception e) {
                    MessageBox.Show("Protected folder counts could not be saved. HLV setup will continue."
                        + Environment.NewLine + e.Message, Title, MessageBoxButtons.OK, MessageBoxIcon.Warning);
                }
                try { if (!wudMigrated) Run(folder, "Update-WudHost.ps1", "-Apply"); }
                catch (InvalidOperationException e) {
                    MessageBox.Show("WUD release verification failed. Check the backup before retrying. HLV setup will continue."
                        + Environment.NewLine + e.Message, Title, MessageBoxButtons.OK, MessageBoxIcon.Warning);
                }
                return 0;
            }
            if (check) {
                if (!wudMigrated) Run(folder, "Update-WudHost.ps1", "");
                Run(folder, "Install.ps1", Directory.Exists(Path.Combine(ApplicationRoot, Release)) ? "-WhatIf" : "-PublishOnly -WhatIf");
                return 0;
            }
            var start = new ProcessStartInfo(Application.ExecutablePath, "--publish") {
                UseShellExecute = true, Verb = "runas", WorkingDirectory = Environment.SystemDirectory
            };
            using (var proc = Process.Start(start)) {
                proc.WaitForExit();
                if (proc.ExitCode != 0) return 1;
            }
            Run(folder, "InstallTaskHost.ps1", "-FinishSession");
            Activate(folder);
            MessageBox.Show("HLV was updated and restarted. HLV now handles GPU reservations, cache checks and three maintenance jobs. It takes over OpenCode and Prism at your next sign-in.", Title);
            return 0;
        } catch (Exception e) {
            if (!check) MessageBox.Show(e.Message, Title, MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 1;
        } finally {
            if (Directory.Exists(folder)) {
                foreach (var file in Directory.GetFiles(folder)) File.Delete(file);
                Directory.Delete(folder);
            }
        }
    }
}
