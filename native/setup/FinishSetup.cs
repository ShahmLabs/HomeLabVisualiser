// Embed HLV.zip, KumaSync.py, HLV.TaskHost.exe, GpuPolicy.py, Update-WudHost.ps1 and InstallTaskHost.ps1 by file name.
using System;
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
