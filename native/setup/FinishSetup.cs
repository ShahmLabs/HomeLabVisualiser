// Embed HLV.zip, KumaSync.py, HLV.TaskHost.exe, GpuPolicy.py, Update-WudHost.ps1 and InstallTaskHost.ps1 by file name.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.IO.Compression;
using System.Reflection;
using System.Security.Cryptography;
using System.Security.Principal;
using System.Windows.Forms;

static class FinishSetup
{
    const string Sync = @"C:\ProgramData\HomeLab\AWAC\whispersubs-monitor-v15\KumaSync.py";
    const string OldSync = "E0F3D3E866316A54772D613713100ADE2BC729BF8ACC19313A268751116D681A";
    const string ApplicationRoot = @"C:\Program Files\HomeLab\HomeLabVisualiser\Application";
    const string Release = "release-183EF01BC213A276";
    const string Title = "HomeLab setup";

    static Stream Bundle(string file)
    {
        return Assembly.GetExecutingAssembly().GetManifestResourceStream(file);
    }

    static string Hash(Stream stream)
    {
        using (stream)
        using (var sha = SHA256.Create())
            return BitConverter.ToString(sha.ComputeHash(stream)).Replace("-", "");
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

    static bool UpdateRequired()
    {
        if ((File.GetAttributes(Sync) & FileAttributes.ReparsePoint) != 0) throw new IOException("Unexpected link at the AWAC target.");
        string current = Hash(File.OpenRead(Sync));
        if (current == Hash(Bundle("KumaSync.py"))) return false;
        if (current != OldSync) throw new IOException("AWAC changed after staging. The newer file has been preserved.");
        return true;
    }

    static void Publish(string folder)
    {
        bool update = UpdateRequired();
        if (!Directory.Exists(Path.Combine(ApplicationRoot, Release))) Run(folder, "Install.ps1", "-PublishOnly");
        if (!Directory.Exists(Path.Combine(ApplicationRoot, Release))) throw new IOException("Unexpected HLV release name.");
        if (!update) return;
        string temp = Sync + "." + Guid.NewGuid().ToString("N");
        using (var dst = new FileStream(temp, FileMode.CreateNew))
        using (var src = Bundle("KumaSync.py")) src.CopyTo(dst);
        if (!UpdateRequired()) { File.Delete(temp); return; }
        File.Replace(temp, Sync, Sync + ".before-hlv");
        if (UpdateRequired()) throw new IOException("AWAC installation failed.");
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
        bool publish = args.Length == 1 && args[0] == "--publish";
        var principal = new WindowsPrincipal(WindowsIdentity.GetCurrent());
        bool admin = principal.IsInRole(WindowsBuiltInRole.Administrator);
        if (admin != publish || args.Length > 0 && !publish && !check) return 2;
        string folder = Path.Combine(admin ? ApplicationRoot : Path.GetTempPath(), "hlv-" + Guid.NewGuid().ToString("N"));
        try {
            Directory.CreateDirectory(folder);
            using (var zip = new ZipArchive(Bundle("HLV.zip"))) {
                foreach (var item in zip.Entries) {
                    if (Path.GetFileName(item.FullName) != item.FullName) throw new IOException("Invalid package entry");
                    item.ExtractToFile(Path.Combine(folder, item.Name));
                }
            }
            foreach (var file in new[] { "HLV.TaskHost.exe", "InstallTaskHost.ps1", "Update-WudHost.ps1", "GpuPolicy.py",
                                         "Assistant.Router.exe", "HomeLink.Gateway.exe", "HLV.Coordinator.exe",
                                         "HLV.Coordinator.dll", "HLV.Coordinator.deps.json", "HLV.Coordinator.runtimeconfig.json" }) {
                using (var dst = new FileStream(Path.Combine(folder, file), FileMode.CreateNew))
                using (var src = Bundle(file)) src.CopyTo(dst);
            }
            Run(folder, "InstallTaskHost.ps1", "-Check");
            if (publish) {
                Publish(folder);
                Run(folder, "InstallTaskHost.ps1", "");
                try { AuditStorage(folder); }
                catch (Exception e) {
                    MessageBox.Show("Protected folder counts could not be saved. HLV setup will continue."
                        + Environment.NewLine + e.Message, Title, MessageBoxButtons.OK, MessageBoxIcon.Warning);
                }
                try { Run(folder, "Update-WudHost.ps1", "-Apply"); }
                catch (InvalidOperationException e) {
                    MessageBox.Show("WUD release verification failed. Check the backup before retrying. HLV setup will continue."
                        + Environment.NewLine + e.Message, Title, MessageBoxButtons.OK, MessageBoxIcon.Warning);
                }
                return 0;
            }
            UpdateRequired();
            if (check) {
                Run(folder, "Update-WudHost.ps1", "");
                Run(folder, "Install.ps1", "-PublishOnly -WhatIf");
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
