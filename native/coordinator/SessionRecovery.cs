using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Text.Json;

sealed class SessionRecovery : BackgroundService
{
    const string Workspace = @"D:\AI\OpenCode\Workspace";
    const string Profile = @"D:\AI\OpenCode\Runtime\config\opencode\opencode.json";
    static readonly string local = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
    static readonly string prism = Path.Combine(local, @"Prism\prism.exe");
    static readonly string maintenance = Path.Combine(local, @"HomeLab\Coordinator\maintenance.flag");
    static readonly HttpClient http = new(new HttpClientHandler { UseProxy = false, AllowAutoRedirect = false })
        { Timeout = TimeSpan.FromSeconds(3) };
    volatile string PrismState = "Starting";
    volatile Task? prismWatcher;
    internal volatile string EditorState = "Starting";

    protected override Task ExecuteAsync(CancellationToken stop) =>
        Task.WhenAll(prismWatcher = WatchPrism(stop), WatchEditor(stop), new GameMemory().Watch(stop));

    internal (bool Up, string Detail) PrismApplication()
    {
        using var app = FindPrism();
        if (app != null && !app.HasExited) return (true, "Prism running in this session");
        string state = PrismState;
        return state is "Closed normally" or "Maintenance" ? (true, state)
            : (false, state == "Running" ? "Prism process missing in this session" : state);
    }

    internal (bool Up, string Detail) PrismRecovery()
    {
        if (LegacyPrismRunning()) return (false, "Legacy Watch-Prism still active in this session");
        var watcher = prismWatcher;
        if (watcher == null) return (false, "HLV Prism recovery has not started");
        if (watcher.IsCompleted) return (false, "HLV Prism recovery ended: " + watcher.Status);
        return (true, "HLV Prism recovery active");
    }

    static Process? FindPrism()
    {
        using var self = Process.GetCurrentProcess();
        Process? match = null;
        foreach (var candidate in Process.GetProcessesByName("prism"))
        {
            try
            {
                if (match == null && candidate.SessionId == self.SessionId &&
                    string.Equals(candidate.MainModule?.FileName, prism, StringComparison.OrdinalIgnoreCase))
                    match = candidate;
            }
            catch (System.ComponentModel.Win32Exception) { }
            catch (InvalidOperationException) { }
            finally { if (candidate != match) candidate.Dispose(); }
        }
        return match;
    }

    static bool LegacyPrismRunning()
    {
        var workers = Process.GetProcessesByName("Watch-Prism");
        using var self = Process.GetCurrentProcess();
        try { return workers.Any(p => p.SessionId == self.SessionId); }
        finally { foreach (var worker in workers) worker.Dispose(); }
    }

    async Task WatchPrism(CancellationToken stop)
    {
        bool closed = false;
        int delay = 10;
        while (!stop.IsCancellationRequested)
        {
            try
            {
                var found = FindPrism();
                if (found == null && !closed && !LegacyPrismRunning() && !File.Exists(maintenance) && File.Exists(prism))
                    found = Process.Start(new ProcessStartInfo(prism, "--background") { UseShellExecute = false, CreateNoWindow = true });
                using var app = found;
                if (app == null)
                    PrismState = closed ? "Closed normally" : File.Exists(maintenance) ? "Maintenance" : "Unavailable";
                else
                {
                    PrismState = "Running";
                    var started = Stopwatch.StartNew();
                    await app.WaitForExitAsync(stop);
                    closed = app.ExitCode == 0;
                    if (closed || started.Elapsed.TotalMinutes >= 5) delay = 10;
                    PrismState = closed ? "Closed normally" : "Restart pending";
                }
            }
            catch (Exception ex) when (!stop.IsCancellationRequested) { PrismState = ex.GetType().Name; }
            await Task.Delay(TimeSpan.FromSeconds(delay), stop);
            if (PrismState is not ("Closed normally" or "Maintenance")) delay = Math.Min(300, delay * 2);
        }
    }

    static async Task<bool> EditorReady(CancellationToken stop)
    {
        using var request = new HttpRequestMessage(HttpMethod.Head, "http://127.0.0.1:28894/");
        using var reply = await http.SendAsync(request, stop);
        return reply.IsSuccessStatusCode;
    }

    // Ignore volatile fields such as expiry. The OpenCode script owns the model and context policy.
    static async Task<string> ContextSignal(CancellationToken stop)
    {
        using var state = JsonDocument.Parse(await http.GetStringAsync("http://127.0.0.1:11434/api/ps", stop));
        var models = state.RootElement.GetProperty("models").EnumerateArray()
            .Where(m => m.GetProperty("device").GetString() == "CUDA0")
            .Select(m => m.GetProperty("digest").GetString() + "/" + m.GetProperty("context_length").GetInt64());
        return string.Join(",", models.Order()) + ":" + File.GetLastWriteTimeUtc(Profile).Ticks +
            ":" + File.GetLastWriteTimeUtc(Path.Combine(Workspace, "opencode.json")).Ticks;
    }

    static async Task<int> EditorPass(int failures, bool sessionReady, CancellationToken stop)
    {
        var info = new ProcessStartInfo(Path.Combine(Environment.SystemDirectory, @"WindowsPowerShell\v1.0\powershell.exe")) {
            WorkingDirectory = Workspace, UseShellExecute = false, CreateNoWindow = true,
            ArgumentList = { "-NoLogo", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "RemoteSigned",
                "-File", Path.Combine(Workspace, @"watchdog\Watch-OpenCode.ps1"), "-SinglePass",
                "-PriorFailures", Math.Clamp(failures - 1, 0, 2).ToString() }
        };
        if (sessionReady) info.ArgumentList.Add("-SessionReady");
        using var worker = Process.Start(info)!;
        using var timeout = CancellationTokenSource.CreateLinkedTokenSource(stop);
        timeout.CancelAfter(TimeSpan.FromSeconds(50));
        try { await worker.WaitForExitAsync(timeout.Token); }
        catch (OperationCanceledException) { if (!worker.HasExited) worker.Kill(); throw; }
        return worker.ExitCode;
    }

    internal static bool SessionRunning()
    {
        dynamic? scheduler = null;
        try
        {
            scheduler = Activator.CreateInstance(Type.GetTypeFromProgID("Schedule.Service", true)!)!;
            scheduler.Connect();
            dynamic folder = scheduler.GetFolder(@"\HomeLab\AI\OpenCode");
            try
            {
                dynamic task = folder.GetTask("MonitorSession");
                try { return task.State == 4; }
                finally { Marshal.ReleaseComObject(task); }
            }
            finally { Marshal.ReleaseComObject(folder); }
        }
        catch (COMException) { return false; } // Keep boot recovery available when the scheduler is offline.
        finally { if (scheduler != null) Marshal.ReleaseComObject(scheduler); }
    }

    internal async Task WatchEditor(CancellationToken stop, bool boot = false)
    {
        bool sessionReady = false;
        string? prior = null;
        int failures = 0;
        while (!stop.IsCancellationRequested)
        {
            if (boot && SessionRunning()) return;
            bool ready = false;
            try { ready = await EditorReady(stop); }
            catch (Exception) when (!stop.IsCancellationRequested) { }
            failures = ready ? 0 : failures + 1;
            if (!ready) sessionReady = false;
            EditorState = ready ? "Responding" : "Unavailable";
            try
            {
                string? signal = null;
                if (ready)
                {
                    try { signal = await ContextSignal(stop); }
                    catch (Exception) when (!stop.IsCancellationRequested) { EditorState = "Responding, model signal unavailable"; }
                }
                if ((!sessionReady || (signal != null && signal != prior)) && !File.Exists(maintenance))
                {
                    int result = await EditorPass(failures, sessionReady, stop);
                    if (boot && result == 75) return; // Sign-in during the health check.
                    sessionReady = ready && result == 0;
                    if (sessionReady) prior = signal;
                    if (failures >= 3) failures = 0;
                    if (result == 10 && ready) EditorState = "Waiting for idle session";
                    if (result != 0 && result != 10) EditorState = "Watchdog exit " + result;
                }
            }
            catch (Exception ex) when (!stop.IsCancellationRequested) { EditorState = ex.GetType().Name; }
            await Task.Delay(TimeSpan.FromSeconds(10), stop);
        }
    }

    internal static async Task<int> Check()
    {
        using var app = FindPrism();
        if (!File.Exists(prism) || !File.Exists(Path.Combine(Workspace, @"watchdog\Watch-OpenCode.ps1"))) return 2;
        if (!await EditorReady(CancellationToken.None)) return 3;
        await ContextSignal(CancellationToken.None);
        return app == null ? 4 : 0;
    }
}
