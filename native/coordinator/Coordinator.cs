using System.Diagnostics;
using System.Text.Json;
using System.Net;
using System.Net.NetworkInformation;
using System.Runtime.InteropServices;

sealed class Coordinator(SessionRecovery? session = null, HomeLinkDisplay? display = null) : BackgroundService
{
    record Check(bool Up, string Detail);
    readonly Dictionary<string, Check> checks = new();
    readonly System.Collections.Concurrent.ConcurrentDictionary<string,(bool Up, string Detail, DateTime Sent)> sent = new();
    readonly Dictionary<string, int> misses = new();
    readonly Dictionary<string, DateTime> cooldown = new();
    readonly HttpClient http = new(new HttpClientHandler { UseProxy = false, AllowAutoRedirect = false })
        { Timeout = TimeSpan.FromSeconds(4) };
    static readonly string root = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "HomeLab", "Coordinator");
    static readonly string docker = @"C:\Program Files\Docker\Docker\resources\bin\docker.exe";
    static readonly string receipt = @"C:\ProgramData\HomeLab\AWAC\gaming-whispersubs-pause.json";
    static readonly string[] restartTasks = { @"\HomeLab\Applications\Assistant\StartRouter", @"\HomeLab\Applications\Assistant\StartGateway",
        @"\HomeLab\AI\StartDocsMCPServer", @"\HomeLab\Services\Nextcloud\CompressUploads", @"\HomeLab\Docker\WUD\StartMobileHost", @"\HomeLab\Applications\AWAC\StartMobileHost" };
    bool once;
    bool? previousRequest;
    bool wingsManaged;

    static (bool Gaming, bool Busy) ReadWorkload(JsonElement data)
    {
        var status = data.GetProperty("status").GetString();
        var speech = data.GetProperty("speech").GetString();
        if (status is not ("up" or "busy") || speech is not ("up" or "busy"))
            throw new InvalidDataException("Invalid router state");
        return (data.GetProperty("gaming").GetBoolean(), status == "busy" || speech == "busy");
    }

    internal (bool? Decision, string Reason) PauseRequest(bool? large, bool busy, ulong? available)
    {
        // Hold the current state between thresholds. An unknown sample breaks the streak.
        (bool? request, string reason) = (large, busy, available) switch
        {
            (null, _, _) => ((bool?)null, "workload_unknown"),
            (false, false, _) => (false, "idle"),
            (_, _, null) => (null, "memory_unknown"),
            (_, _, < (3UL << 30)) => (true, "sustained_pressure"),
            (_, _, >= (5UL << 30)) => (false, "memory_recovered"),
            _ => (null, "between_thresholds")
        };
        bool? decision = request;
        if (request == true && available < (1536UL << 20)) reason = "urgent_pressure";
        else if (request.HasValue && request != previousRequest)
        {
            decision = null;
            reason = request.Value ? "confirming_pressure" : "confirming_release";
        }
        previousRequest = request;
        return (decision, reason);
    }
    protected override Task ExecuteAsync(CancellationToken token) => Run(false, token);

    static void Save(string name, object data)
    {
        var path = Path.Combine(root, name);
        File.WriteAllText(path + ".new", JsonSerializer.Serialize(data));
        File.Move(path + ".new", path, true);
    }

    public async Task Run(bool preview, CancellationToken token)
    {
        once = preview;
        Directory.CreateDirectory(root);
        using var lease = new FileStream(Path.Combine(root, preview ? "preview.lock" : "service.lock"), FileMode.OpenOrCreate, FileAccess.Write, FileShare.None);
        do
        {
            try
            {
                checks.Clear();
                wingsManaged = false;
                bool? large = null;
                bool gaming = false, busy = false;
                var residency = AwacTelemetry.Read(token);
                try
                {
                    using var reply = JsonDocument.Parse(await http.GetStringAsync("http://127.0.0.1:18791/health", token));
                    (gaming, busy) = ReadWorkload(reply.RootElement);
                    checks["Host/Assistant router"] = new(true, busy ? "busy" : "up");
                }
                catch (Exception ex) { checks["Host/Assistant router"] = new(false, ex.GetType().Name); }
                try
                {
                    large = await residency;
                    checks["Host/AWAC residency"] = new(true, large switch { true => "Large model", false => "Normal", null => "Transition" });
                }
                catch (Exception ex) when (!token.IsCancellationRequested)
                {
                    checks["Host/AWAC residency"] = new(false, ex is InvalidDataException ? ex.Message :
                        "AWAC telemetry " + (ex is OperationCanceledException ? "timed out" : ex.GetType().Name));
                }
                Observe("Windows services", WindowsServices);
                docsReady = await DocsReady(token);
                apiStatus = await NotificationStatus(8718, token);
                bridgeStatus = await NotificationStatus(8719, token);
                checks["Host/HLV Coordinator"] = new(true, "Inventory and probe retries checked");
                Dictionary<string,string>? feeds = null;
                try { feeds = await ReadProbeFailures(token); }
                catch (Exception ex) {
                    retryProbes.Clear();
                    checks["Host/HLV Coordinator"] = new(false, "Probe check failed: " + ex.GetType().Name);
                }
                if (!preview) RecoverMediaReleases();
                Observe("Windows tasks", Tasks);
                Observe("Host processes", Hosts);
                var available = CacheRelief.AvailableBytes();
                var policy = PauseRequest(checks["Host/Assistant router"].Up ? large : null, busy, available);
                try { await Containers(large, gaming, policy.Decision, token); }
                catch (Exception ex) { checks["Host/Docker inventory"] = new(false, ex.GetType().Name); }
                if (preview) checks["Host/New inventory"] = new(true, "Preview");
                else
                {
                    using var budget = CancellationTokenSource.CreateLinkedTokenSource(token);
                    budget.CancelAfter(TimeSpan.FromSeconds(30));
                    try { await Publish(feeds, budget.Token); }
                    catch (OperationCanceledException) when (!token.IsCancellationRequested)
                    {
                        checks["Host/HLV Coordinator"] = new(false, "Kuma push deadline exceeded");
                    }
                    catch (Exception ex) when (ex is IOException or UnauthorizedAccessException or JsonException or InvalidDataException)
                    {
                        checks["Host/New inventory"] = checks["Host/HLV Coordinator"] = new(false, "Kuma push map unavailable");
                    }
                }
                var aiPause = new {
                    availableMiB = available >> 20,
                    recommendation = policy.Decision switch { true => "pause", false => "resume", _ => "hold" },
                    reason = policy.Reason,
                    maintenance = File.Exists(Path.Combine(root, "maintenance.flag"))
                };
                Save(preview ? "preview.json" : "status.json", new { at = DateTime.UtcNow, large, gaming, aiPause, checks });
            }
            catch (Exception ex)
            {
                if (preview) throw;
                try { Save("last-error.json", new { at = DateTime.UtcNow, error = ex.GetType().Name }); }
                catch (Exception logError) when (logError is IOException or UnauthorizedAccessException) { }
            }
            if (preview) return;
            await Task.Delay(TimeSpan.FromSeconds(45), token);
        } while (!token.IsCancellationRequested);
    }

    void Observe(string name, Action action)
    {
        try { action(); checks["Host/" + name] = new(true, "Collected"); }
        catch (Exception ex) { checks["Host/" + name] = new(false, ex.GetType().Name); }
    }

    void Recover(string key, bool up, Action restart)
    {
        if (up || once || File.Exists(Path.Combine(root, "maintenance.flag")))
        {
            misses.Remove(key);
            return;
        }
        misses[key] = misses.GetValueOrDefault(key) + 1;
        if (misses[key] < 3 || cooldown.GetValueOrDefault(key) > DateTime.UtcNow) return;
        cooldown[key] = DateTime.UtcNow.AddMinutes(15);
        try { restart(); }
        catch (Exception ex) { checks[key] = new(false, "Restore failed: " + ex.GetType().Name); }
    }

    void WindowsServices()
    {
        dynamic locator = Activator.CreateInstance(Type.GetTypeFromProgID("WbemScripting.SWbemLocator", true)!)!;
        try
        {
            dynamic wmi = locator.ConnectServer(".", @"root\cimv2");
            try
            {
                const string query = "SELECT Name,PathName,State,ExitCode FROM Win32_Service WHERE StartMode='Auto'";
                string windows = Environment.GetFolderPath(Environment.SpecialFolder.Windows) + "\\";
                string microsoft = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.CommonApplicationData), "Microsoft") + "\\";
                int seen = 0;
                foreach (dynamic item in wmi.ExecQuery(query))
                {
                    try
                    {
                        string name = item.Properties_.Item("Name").Value;
                        string binary = ((string?)item.Properties_.Item("PathName").Value ?? "").TrimStart('"');
                        if (name != "sshd" && (binary.StartsWith(windows, StringComparison.OrdinalIgnoreCase) ||
                            binary.StartsWith(microsoft, StringComparison.OrdinalIgnoreCase) ||
                            binary.StartsWith(@"\SystemRoot\", StringComparison.OrdinalIgnoreCase))) continue;
                        string state = item.Properties_.Item("State").Value;
                        bool idle = name == "edgeupdate" && state == "Stopped" && item.Properties_.Item("ExitCode").Value == 0;
                        checks["Service/" + name] = new(state == "Running" || idle, idle ? "On demand: clean exit" : state);
                        seen++;
                    }
                    finally { Marshal.ReleaseComObject(item); }
                }
                if (seen == 0) throw new InvalidDataException();
            }
            finally { Marshal.ReleaseComObject(wmi); }
        }
        finally { Marshal.ReleaseComObject(locator); }
    }

    bool docsReady;

    async Task<bool> DocsReady(CancellationToken token)
    {
        try
        {
            // This POST-only endpoint rejects GET without starting an MCP session.
            using var response = await http.GetAsync("http://127.0.0.1:6280/mcp", token);
            if (response.StatusCode != System.Net.HttpStatusCode.MethodNotAllowed) return false;
            using var reply = JsonDocument.Parse(await response.Content.ReadAsByteArrayAsync(token));
            return reply.RootElement.GetProperty("jsonrpc").GetString() == "2.0" &&
                reply.RootElement.GetProperty("error").GetProperty("code").GetInt32() == -32000;
        }
        catch (Exception) when (!token.IsCancellationRequested) { return false; }
    }

    string? apiStatus, bridgeStatus;

    async Task<string?> NotificationStatus(int port, CancellationToken token)
    {
        try
        {
            using var response = await http.GetAsync($"http://127.0.0.1:{port}/healthz", token);
            using var reply = JsonDocument.Parse(await response.Content.ReadAsByteArrayAsync(token));
            return reply.RootElement.GetProperty("status").GetString() switch
            {
                "ok" when response.IsSuccessStatusCode => "ok",
                "worker stopped" => "Notification delivery worker stopped",
                "queue stalled" => "Notification queue stalled for over 90 seconds",
                _ => null
            };
        }
        catch (Exception) when (!token.IsCancellationRequested) { return null; }
    }

    void CheckNotification(string key, int port, string? status, bool dependencyReady, int state, Action start)
    {
        bool ready = status == "ok";
        bool occupied = !ready && IPGlobalProperties.GetIPGlobalProperties().GetActiveTcpListeners().Any(p => p.Port == port);
        checks[key] = new(ready, ready ? "HTTP health OK" : occupied ? status ?? $"Unhealthy listener on TCP {port}" :
            !dependencyReady ? "Waiting for notification API" : $"Missing listener on TCP {port}");
        Recover(key, ready || occupied || !dependencyReady || state != 3, start);
    }

    static bool Overdue(dynamic task)
    {
        dynamic triggers = task.Definition.Triggers;
        if (triggers.Count != 1) return false;
        dynamic trigger = triggers.Item(1);
        if (trigger.Type != 1 || string.IsNullOrEmpty((string?)trigger.Repetition.Interval)) return false;
        var period = System.Xml.XmlConvert.ToTimeSpan((string)trigger.Repetition.Interval);
        if (period <= TimeSpan.Zero || period > TimeSpan.FromHours(1)) return false;
        DateTime last = task.LastRunTime;
        if (DateTime.TryParse((string)trigger.StartBoundary, out DateTime start) && start > last) last = start;
        return DateTime.Now - last > period + period + TimeSpan.FromSeconds(90);
    }

    readonly HashSet<string> retryProbes = new();

    async Task<Dictionary<string,string>> ReadProbeFailures(CancellationToken token)
    {
        retryProbes.Clear();
        const string query = "SELECT m.id, CASE WHEN description LIKE 'HLV Coordinator / %' " +
            "THEN substr(description, length('HLV Coordinator / ')+1) END AS feed, NULL AS destination " +
            "FROM monitor m WHERE m.active=1 AND m.type='push' " +
            "AND (SELECT status FROM heartbeat WHERE monitor_id=m.id ORDER BY time DESC,id DESC LIMIT 1) IN (0,2) " +
            "UNION ALL SELECT NULL, substr(description, length('HLV Coordinator / ')+1), push_token FROM monitor " +
            "WHERE active=1 AND type='push' AND description LIKE 'HLV Coordinator / %'";
        var rows = await Docker(token, "exec", "local-uptime-kuma", "sqlite3", "-readonly", "-json", "/app/data/kuma.db", query);
        return ReadFeeds(rows, @"D:\Docker\Maintenance\Kuma-Collectors\monitors.json");
    }

    Dictionary<string,string> ReadFeeds(string rows, string collectorFile)
    {
        using var data = JsonDocument.Parse(rows);
        // Only retry the publishers. Never replay the jobs they report on.
        var failed = new HashSet<int>();
        var feeds = new Dictionary<string,string>();
        foreach (var row in data.RootElement.EnumerateArray())
        {
            string? key = row.GetProperty("feed").GetString();
            var id = row.GetProperty("id");
            if (id.ValueKind == JsonValueKind.Number)
            {
                // A stale Down or Pending heartbeat needs a current result even inside the normal send interval.
                if (key != null) sent.TryRemove(key, out _);
                else failed.Add(id.GetInt32());
            }
            else if (key != null && !feeds.TryAdd(key, row.GetProperty("destination").GetString() ?? "")) feeds[key] = "";
        }
        if (failed.Remove(118)) retryProbes.Add(@"\HomeLab\Applications\Assistant\CheckHealth");
        if (failed.Remove(86)) retryProbes.Add(@"\HomeLab\AI\Ollama\VerifyInferenceReadiness");
        if (failed.Count != 0)
        {
            try
            {
                using var config = JsonDocument.Parse(File.ReadAllBytes(collectorFile));
                if (config.RootElement.GetProperty("monitors").EnumerateArray().Any(row => failed.Contains(row.GetProperty("monitor_id").GetInt32())))
                    retryProbes.Add(@"\HomeLab\Monitoring\Kuma\CollectHealth");
            }
            catch (Exception ex) when (ex is IOException or UnauthorizedAccessException or JsonException or
                                       KeyNotFoundException or InvalidOperationException or FormatException)
            {
                checks["Host/HLV Coordinator"] = new(false, "Kuma collector list unavailable: " + ex.GetType().Name);
            }
        }
        return feeds;
    }

    void RetryProbe(string key, DateTime last, Action run)
    {
        if (once || DateTime.Now - last < TimeSpan.FromMinutes(1) || cooldown.GetValueOrDefault(key) > DateTime.UtcNow ||
            File.Exists(Path.Combine(root, "maintenance.flag"))) return;
        cooldown[key] = DateTime.UtcNow.AddMinutes(2);
        try { run(); }
        catch (Exception ex) { checks[key] = new(false, "Probe retry failed: " + ex.GetType().Name); }
    }

    void RecoverMediaReleases()
    {
        var pending = Path.Combine(root, "MediaReleases");
        if (!Directory.Exists(pending)) return;
        const string key = "Host/HLV Coordinator";
        try
        {
            if (!Directory.EnumerateFiles(pending, "*.pending").Any()) return;
            const string controller = @"C:\Program Files\HomeLab\AWAC\Controller";
            using var child = Process.Start(new ProcessStartInfo(Path.Combine(controller, @".venv\Scripts\python.exe"))
            {
                UseShellExecute = false, CreateNoWindow = true, WorkingDirectory = controller,
                ArgumentList = { "-I", "-B", "-c", "import sys;sys.path.insert(0,sys.argv[1]);from worker_pipe_client import retry_releases;sys.exit(retry_releases())", controller }
            })!;
            if (!child.WaitForExit(4000)) child.Kill(true);
            else if (child.ExitCode == 0) return;
            checks[key] = new(false, "Media completion pending. Retrying through AWAC-Workers. Check the controller and MediaReleases folder.");
        }
        catch (Exception ex)
        {
            checks[key] = new(false, "Cannot retry media completion: " + ex.GetType().Name);
        }
    }

    static Dictionary<string,string> ReadTaskHolds()
    {
        const string policy = @"C:\Program Files\HomeLab\Maintenance\Coordinator\HlvWorkloads.py";
        if (!File.Exists(policy)) return new();
        using var process = Process.Start(new ProcessStartInfo(@"C:\Program Files\HomeLab\AWAC\Controller\.venv\Scripts\python.exe")
        {
            UseShellExecute = false, CreateNoWindow = true, RedirectStandardOutput = true,
            ArgumentList = { "-I", "-B", policy }
        })!;
        if (!process.WaitForExit(4000))
        {
            process.Kill(true);
            return new();
        }
        if (process.ExitCode != 0) return new();
        return JsonSerializer.Deserialize<Dictionary<string,string>>(process.StandardOutput.ReadToEnd()) ?? new();
    }

    Dictionary<string,string>? taskHolds;

    static Check AuditSample(string directory, DateTimeOffset now)
    {
        var options = new EnumerationOptions { AttributesToSkip = FileAttributes.ReparsePoint };
        // Keep the previous segment eligible while a new recorder writes its first sample.
        var segment = new[] { "1d", "7d" }
            .SelectMany(period => new DirectoryInfo(directory).EnumerateDirectories($"audit-{period}-????????-??????", options)
                .OrderByDescending(d => d.Name).Take(2))
            .SelectMany(d => d.EnumerateDirectories("writes-????????-??????", options))
            .OrderByDescending(d => d.Name)
            .FirstOrDefault(d => File.Exists(Path.Combine(d.FullName, "status.json")) || File.Exists(Path.Combine(d.FullName, "error.txt")));
        if (segment == null) return new(false, "No SSD write samples in WuWaDiagnostics");
        if (File.Exists(Path.Combine(segment.FullName, "error.txt"))) return new(false, $"Recorder failed. See {segment.Name}/error.txt");
        var file = new FileInfo(Path.Combine(segment.FullName, "status.json"));
        if (file.Length > 1048576 || file.Attributes.HasFlag(FileAttributes.ReparsePoint)) return new(false, "Invalid recorder status file");
        using var stream = file.Open(FileMode.Open, FileAccess.Read, FileShare.ReadWrite | FileShare.Delete);
        using var status = JsonDocument.Parse(stream);
        var sample = status.RootElement;
        if (!sample.TryGetProperty("last_sample", out var last))
        {
            // The recorder publishes its start before the first ten-second sample.
            if (sample.GetProperty("samples").GetInt32() == 0 && sample.GetProperty("state").GetString() == "running" &&
                sample.TryGetProperty("start", out var start) && start.TryGetDateTimeOffset(out var began) &&
                (now - began).TotalSeconds is >= 0 and <= 30 && sample.GetProperty("stop").GetDateTimeOffset() > now)
                return new(true, "SSD recorder starting. Waiting for first sample");
            return new(false, "SSD recorder has no sample timestamp. Check the SSD audit task");
        }
        var age = now - last.GetDateTimeOffset();
        var overdue = now - sample.GetProperty("stop").GetDateTimeOffset();
        if (sample.GetProperty("samples").GetInt32() < 1 || age.TotalSeconds < -30) return new(false, "Invalid SSD sample count or timestamp");
        if (sample.GetProperty("state").GetString() == "finished" && overdue.TotalSeconds >= -30 &&
            Math.Abs((age - overdue).TotalSeconds) <= 30)
            return new(true, "Timed SSD audit completed at " + last.GetDateTimeOffset().ToString("g"));
        if (age.TotalMinutes > 3) return new(false, $"Last SSD sample {age.TotalMinutes:F0} min ago. Check the SSD audit task");
        if (overdue.TotalMinutes > 3) return new(false, "SSD audit did not finish by its deadline");
        return sample.GetProperty("state").GetString() switch
        {
            "running" => new(true, $"Last SSD sample {age.TotalSeconds:F0}s ago"),
            _ => new(false, "SSD audit stopped before its deadline")
        };
    }

    [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    static extern bool WaitNamedPipeW(string name, uint timeout);

    static Check SharedLabMcp(out bool missing)
    {
        missing = false;
        if (WaitNamedPipeW(@"\\.\pipe\ShahmLabs.LabMCP.v1", 100))
            return new(true, "Shared MCP listener ready");
        int error = Marshal.GetLastWin32Error();
        if (error == 2)
        {
            // An on-demand client may have started the host outside Task Scheduler.
            var hosts = Process.GetProcessesByName("LabMCP.Shared");
            missing = hosts.Length == 0;
            foreach (var host in hosts) host.Dispose();
        }
        return new(false, "LabMCP pipe unavailable, Windows error " + error);
    }

    static void StartSharedLabMcp(dynamic task)
    {
        const string directory = @"D:\Projects\LabMCP";
        var definition = task.Definition;
        if (task.Path != @"\LabMCP Shared Service" || definition.Principal.RunLevel != 0 ||
            definition.Settings.MultipleInstances != 2 || definition.Actions.Count != 1)
            throw new InvalidOperationException("LabMCP registration changed");
        var action = definition.Actions.Item(1);
        if (action.Type != 0 || action.Path != directory + @"\.venv\Scripts\LabMCP.Shared.exe" ||
            action.WorkingDirectory != directory || !string.IsNullOrEmpty((string?)action.Arguments))
            throw new InvalidOperationException("LabMCP action changed");
        SharedLabMcp(out bool missing);
        if (missing && task.Enabled && task.State == 3) task.Run(null);
    }

    void StartupTask(dynamic folder, string taskName, string name)
    {
        string key = "Host/" + name;
        try
        {
            dynamic task = folder.GetTask(taskName);
            try
            {
                int state = task.State;
                int result = task.LastTaskResult;
                if (state == 1)
                {
                    misses.Remove(key);
                    checks[key] = new(false, taskName + " disabled");
                }
                else if (name == "LabMCP")
                {
                    checks[key] = SharedLabMcp(out bool missing);
                    Recover(key, !missing || state != 3, () => StartSharedLabMcp(task));
                }
                else
                    checks[key] = state is 2 or 4 || (state == 3 && result == 0) ? new(true, "Startup succeeded or in progress")
                        : new(false, FailureDetail(taskName, result, (DateTime)task.LastRunTime));
            }
            finally { Marshal.ReleaseComObject(task); }
        }
        catch (Exception ex)
        {
            misses.Remove(key);
            checks[key] = new(false, taskName + " check failed: " + ex.GetType().Name);
        }
    }

    void Tasks()
    {
        taskHolds = null;
        dynamic scheduler = Activator.CreateInstance(Type.GetTypeFromProgID("Schedule.Service", true)!)!;
        try
        {
            scheduler.Connect();
            Visit(scheduler.GetFolder(@"\HomeLab"));
            dynamic folder = scheduler.GetFolder(@"\");
            try
            {
                const string audit = "Host/SSD write audit";
                try
                {
                    checks[audit] = AuditSample(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "WuWaDiagnostics"), DateTimeOffset.Now);
                }
                catch (Exception ex)
                {
                    checks[audit] = new(false, "SSD recorder status unavailable: " + ex.GetType().Name);
                }
                StartupTask(folder, "Custom - Startup - Steam", "Steam startup");
                StartupTask(folder, "LabMCP Shared Service", "LabMCP");
            }
            finally { Marshal.ReleaseComObject(folder); }
        }
        finally { Marshal.ReleaseComObject(scheduler); }
    }

    static string DashboardFailure(string approvalPath, string packagePath)
    {
        var approval = new FileInfo(approvalPath);
        var package = new FileInfo(packagePath);
        if (!approval.Exists || approval.Length > 1024) return "WUD-dashboard.sha256 missing or oversized";
        if (!package.Exists || package.Length is 0 or > 1048576) return "WUD PackageHashes.json missing, empty or oversized";
        string recorded = File.ReadAllText(approvalPath);
        string expected = Convert.ToHexString(System.Security.Cryptography.SHA256.HashData(File.ReadAllBytes(packagePath)));
        if (recorded == expected) return "Dashboard package fingerprint currently matches. Check individual files and the poll log";
        if (recorded.Trim().Equals(expected, StringComparison.OrdinalIgnoreCase))
            return "WUD-dashboard.sha256 formatting mismatch. Expected 64 uppercase characters without whitespace or newline";
        return "WUD-dashboard.sha256 does not match PackageHashes.json. Verify the approved release";
    }

    static string FailureDetail(string path, int code, DateTime started)
    {
        string name = Path.GetFileName(path);
        string reason = (uint)code switch
        {
            2 when name == "InstallUpdates" => @"WinGet could not verify an installed version. See Verification in %LOCALAPPDATA%\ShahmMaintenance\Logs\Updates-*.log",
            1 when name == "InstallUpdates" => @"Windows package maintenance failed. See %LOCALAPPDATA%\ShahmMaintenance\Logs\Updates-*.log",
            1 when name == "StartOpenRGB" => "OpenRGB controller blocked. Check %LOCALAPPDATA%/OpenRGB-Controller/Controller.log",
            3 when name == "StartOpenRGB" => "An OpenRGB display controller already owns this session",
            75 when name == "CompressUploads" => "Watcher exited unexpectedly. Check the single-instance lock and upload compression log",
            1 when name == "CompressUploads" => "Nextcloud upload watcher failed. Check Upload-Compression/logs/events.log",
            0x80070002 => "Executable or script missing",
            0x80070005 => "Access denied",
            0x8007010B => "Invalid working directory",
            0x8007052E => "Task account sign-in failed",
            0x800710E0 => "Task Scheduler declined launch. Check for a missed schedule (event 153) or unmet start conditions",
            1 when name == "ProcessDashboardRequests" => @"Dashboard poll failed. Check WUD-dashboard.sha256 against PackageHashes.json and the poll log",
            1 when name == "VerifyScanFreshness" => @"Check WUD State\scheduled-scan-health.json for the last completed registry scan",
            1 when name == "CoordinateManagedUpdates" => @"Managed update failed. Check WUD-Custom-Updates\coordinator-runs for this run",
            0xC000013A => "Process interrupted",
            0x41306 => "Task terminated",
            0xC0000005 => "Process access violation",
            _ => "Check Task Scheduler history for " + path
        };
        try
        {
            // Only publish known diagnostics. Raw logs can contain URLs or tokens.
            if (name == "ProcessDashboardRequests" && code == 1)
                reason = DashboardFailure(@"C:\Program Files\HomeLab\WUD-dashboard.sha256",
                    @"D:\Docker\Maintenance\WUD-Custom-Updates\V19-Automatic\PackageHashes.json");
            if (name == "CheckMonitorRemote" && code == 1)
            {
                reason = @"Home Link check failed. See D:\AI\MonitorRemote\logs\health.json";
                var file = new FileInfo(@"D:\AI\MonitorRemote\logs\health.json");
                if (file.Exists && file.Length <= 16384 && file.LastWriteTime >= started)
                {
                    using var doc = JsonDocument.Parse(File.ReadAllBytes(file.FullName));
                    var data = doc.RootElement;
                    if (data.TryGetProperty("time", out var stamp) && stamp.TryGetInt64(out long time) &&
                        Math.Abs((double)time - new DateTimeOffset(started).ToUnixTimeSeconds()) <= 5 &&
                        data.TryGetProperty("local", out var local) && data.TryGetProperty("route", out var route))
                    {
                        reason = local.GetString() switch
                        {
                            "ready" when route.GetString() == "unreachable" => "Home Link display ready locally. Check Tailscale Serve on 9446",
                            "ready" when route.GetString() == "missing host" => "Missing or invalid Home Link display-host.txt",
                            "port conflict" => "Another process owns Home Link display port 28896",
                            "auth failed" => "Home Link display key missing or rejected",
                            "duplicate" => "Multiple HLV display hosts in this session",
                            "unresponsive" or "invalid status" or "status unavailable" => "No valid display status from HLV on 28896",
                            "retry limit" => "HLV reached three recovery attempts in 30 minutes",
                            "session disabled" => "HLV MonitorSession task disabled",
                            "session pending" or "start" or "start failed" => "HLV session unavailable. Check MonitorSession task history",
                            _ => reason
                        };
                    }
                }
            }
            else if (name == "VerifyScanFreshness" && code == 1)
            {
                var file = new FileInfo(@"D:\Docker\Compose\wud\State\scheduled-scan-health.json");
                if (file.Exists && file.Length <= 16384 && file.LastWriteTime >= started)
                {
                    using var doc = JsonDocument.Parse(File.ReadAllBytes(file.FullName));
                    var data = doc.RootElement;
                    if (data.TryGetProperty("checkedAt", out var check) && check.TryGetDateTimeOffset(out var time)
                        && Math.Abs((time.LocalDateTime - started).TotalSeconds) < 60
                        && data.TryGetProperty("status", out var status) && status.GetString() == "STALE"
                        && data.TryGetProperty("lastScan", out var last) && last.TryGetDateTimeOffset(out var scan))
                        reason = $"Registry scan overdue. Last completed {scan.LocalDateTime:yyyy-MM-dd HH:mm:ss}";
                }
            }
            else if (name == "CoordinateManagedUpdates" && code == 1)
            {
                var logs = new DirectoryInfo(@"D:\Docker\Maintenance\WUD-Custom-Updates\coordinator-runs");
                var log = logs.EnumerateFiles($"{started:yyyyMMdd-HH}*.log")
                    .Where(f => f.LastWriteTime >= started && f.Length <= 1048576
                        && DateTime.TryParseExact(Path.GetFileNameWithoutExtension(f.Name), "yyyyMMdd-HHmmss-fff",
                            System.Globalization.CultureInfo.InvariantCulture, System.Globalization.DateTimeStyles.None, out var run)
                        && run >= started && run < started.AddMinutes(1))
                    .OrderBy(f => f.LastWriteTimeUtc).FirstOrDefault();
                if (log != null && File.ReadLines(log.FullName).Any(line =>
                    line.Contains("managed-update.lock") && line.Contains("being used by another process")))
                    reason = "Another process held managed-update.lock. See " + log.Name;
            }
            else if (name == "CoordinateAutomaticUpdates" && (uint)code != 0x800710E0)
            {
                var reports = new DirectoryInfo(@"D:\Docker\Maintenance\WUD-Custom-Updates\V19-Automatic\Reports");
                var report = reports.EnumerateFiles("WUD-V19-Automatic-*.json")
                    .Where(f => f.LastWriteTime >= started && f.Length <= 1048576)
                    .OrderByDescending(f => f.LastWriteTimeUtc).FirstOrDefault();
                if (report != null)
                {
                    using var doc = JsonDocument.Parse(File.ReadAllText(report.FullName));
                    var data = doc.RootElement;
                    if (data.TryGetProperty("StartedUtc", out var stamp) && stamp.TryGetDateTimeOffset(out var run)
                        && Math.Abs((run.LocalDateTime - started).TotalSeconds) < 60)
                    {
                        var error = data.TryGetProperty("Error", out var field) ? field.GetString() ?? "" : "";
                        string[] known = { "Media dispatcher stopped at ", "Maintenance tasks active: ",
                            "Upcoming maintenance: ", "Package fingerprint drift: ", "Protected production source changed: " };
                        reason = known.Any(error.StartsWith) && System.Text.RegularExpressions.Regex.IsMatch(error, @"^[A-Za-z0-9 .,():_-]{1,130}$")
                            ? error : "Update checks failed";
                        reason += " · " + report.Name;
                    }
                }
            }
            if (name == "MaintainWhisperSubsMonitoring")
            {
                var file = new FileInfo(@"C:\ProgramData\HomeLab\AWAC\whispersubs-monitor-v15\sync.log");
                if (file.Exists && file.LastWriteTime >= started && file.Length < 1048576)
                {
                    var line = File.ReadLines(file.FullName).LastOrDefault() ?? "";
                    if (line.Contains("Command failed: docker.exe")) reason = "Kuma check via Docker failed. See whispersubs-monitor-v15/sync.log";
                    else if (line.Contains("WinError 2]")) reason = "AWAC endpoint or command missing. Check controller startup and whispersubs-monitor-v15/sync.log";
                    else if (line.Contains("WinError 231")) reason = "AWAC command pipe busy. Check model transition and whispersubs-monitor-v15/sync.log";
                    else if (line.Contains("maintenance mismatch retained")) reason = "AWAC busy. WhisperSubs maintenance differs from its gate. Retry after model transition";
                    else if (line.Contains("Maintenance writer busy")) reason = "Another operation is changing maintenance. Check the next scheduled run";
                    else if (line.Contains("Uncertain workload state")) reason = "AI state uncertain. Existing WhisperSubs maintenance retained";
                    else if (line.Contains("scope drift")) reason = "WhisperSubs maintenance scope changed. Check monitors 110 and 111";
                }
            }
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException or InvalidOperationException or JsonException or FormatException) { }
        return $"{name} failed at {started:yyyy-MM-dd HH:mm:ss} · exit {code} (0x{code:X8}) · {reason}";
    }

    DateTime controllerStarted;
    FileInfo? controllerPulse;

    Check ControllerProgress(string directory, DateTime started, DateTime now)
    {
        // AWAC creates one progress file per run. Only its own watchdog may initiate recovery.
        try
        {
            if (started != controllerStarted)
            {
                controllerStarted = started;
                controllerPulse = null;
            }
            controllerPulse?.Refresh();
            if (controllerPulse == null || !controllerPulse.Exists)
            {
                controllerPulse = new DirectoryInfo(directory).EnumerateFiles("r11-progress-*.pulse")
                    .Where(f => f.Name.Length == 51 && Guid.TryParseExact(f.Name.AsSpan(13, 32), "N", out _) &&
                        !f.Attributes.HasFlag(FileAttributes.ReparsePoint) && f.CreationTimeUtc >= started.AddSeconds(-1))
                    .MaxBy(f => f.CreationTimeUtc);
            }
            if (controllerPulse == null || controllerPulse.Length == 0)
                return (now - started).TotalSeconds < 180 ? new(true, "Waiting for AWAC controller startup") :
                    new(false, "No AWAC progress for this run. Check Controller/state/supervisor-r11-*.log");
            if (controllerPulse.Attributes.HasFlag(FileAttributes.ReparsePoint)) return new(false, "Unexpected AWAC progress file link");
            var age = now - controllerPulse.LastWriteTimeUtc;
            if (age.TotalSeconds < -30) return new(false, "AWAC progress timestamp is in the future. Check system time");
            if (age.TotalSeconds >= 180)
                return new(false, $"AWAC progress stalled for {age.TotalSeconds:F0}s. Check Controller/state/supervisor-r11-*.log");
            using var pulse = controllerPulse.Open(FileMode.Open, FileAccess.Read, FileShare.ReadWrite | FileShare.Delete);
            pulse.Seek(-1, SeekOrigin.End);
            return pulse.ReadByte() switch
            {
                '.' => new(true, "AWAC controller progress current"),
                'M' => new(false, "HLV media listener unavailable. Retrying HEVC and PhotoPrism admission. Check Controller/state/supervisor-r11-*.log"),
                _ => new(false, "Unrecognized AWAC progress signal")
            };
        }
        catch (Exception ex) when (ex is UnauthorizedAccessException or IOException)
        {
            return new(false, "Cannot read AWAC controller progress: " + ex.GetType().Name);
        }
    }

    static Check GameRelayStatus(string file, DateTimeOffset started, DateTimeOffset now)
    {
        // A full address refresh can wait on five 25-second commands plus the 30-second loop.
        var waiting = now - started < TimeSpan.FromMinutes(3);
        try
        {
            using var pulse = File.Open(file, FileMode.Open, FileAccess.Read, FileShare.ReadWrite | FileShare.Delete);
            using var doc = JsonDocument.Parse(pulse);
            var data = doc.RootElement;
            long at = data.GetProperty("at").GetInt64();
            if (at < started.ToUnixTimeSeconds() && waiting) return new(true, "Waiting for IPv6 relay startup");
            if (at < started.ToUnixTimeSeconds() || at > now.ToUnixTimeSeconds() || at < now.ToUnixTimeSeconds() - 180)
                return new(false, "IPv6 relay heartbeat stale or clock mismatch");
            if (data.TryGetProperty("relay_ok", out var relayOk) && !relayOk.GetBoolean())
                return new(false, "IPv6 relay listener disconnected");
            if (!data.GetProperty("router_matches").GetBoolean()) return new(false, "IPv6 address differs from the configured router destination");
            if (!data.GetProperty("dns").GetBoolean()) return new(false, "IPv6 relay DNS sync failed");
            if (data.TryGetProperty("docker_ok", out var dockerOk) && !dockerOk.GetBoolean())
                return new(false, "IPv6 relay cannot read Docker game status");
            return new(true, data.GetProperty("game").GetBoolean() ? "IPv6 relay active" : "IPv6 relay on standby");
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException or JsonException or
                                   InvalidOperationException or KeyNotFoundException or FormatException)
        {
            return waiting ? new(true, "Waiting for IPv6 relay startup") : new(false, "IPv6 relay heartbeat unavailable: " + ex.GetType().Name);
        }
    }

    static Check LightingStatus(TimeSpan elapsed, int servers, System.Net.IPEndPoint[] listeners)
    {
        var sdk = listeners.Where(p => p.Port == 46742).ToArray();
        if (servers > 1) return new(false, "Multiple OpenRGB processes. The controller blocks profile changes");
        if (sdk.Any(p => !p.Address.Equals(System.Net.IPAddress.Loopback) && !p.Address.Equals(System.Net.IPAddress.IPv6Loopback)))
            return new(false, "OpenRGB SDK must listen only on loopback. Check TCP 46742");
        if (servers == 1 && sdk.Any(p => p.Address.Equals(System.Net.IPAddress.Loopback)))
            return new(true, "Controller running. OpenRGB SDK listening on 127.0.0.1:46742");
        if (elapsed < TimeSpan.FromMinutes(2)) return new(true, "Waiting for OpenRGB SDK startup");
        return new(false, servers == 0 ? "OpenRGB absent. Check OpenRGB-Controller/Controller.log" :
            "OpenRGB SDK missing on 127.0.0.1:46742. Check OpenRGB-Controller/Controller.log");
    }

    void Visit(dynamic folder)
    {
        try
        {
            foreach (dynamic task in folder.GetTasks(1))
            {
                try
                {
                    string path = task.Path;
                    int state = task.State, result = task.LastTaskResult;
                    string key = "Task" + path.Replace('\\', '/').Substring(8);
                    if (state == 1)
                    {
                        if (key == WingsPolicy.Monitor && File.Exists(Path.Combine(AppContext.BaseDirectory, "wings.enabled")))
                        {
                            wingsManaged = true;
                            checks[key] = new(false, "Waiting for Docker inventory");
                        }
                        if (key is "Task/AI/Ollama/VerifyInferenceReadiness" or "Task/Services/PhotoPrism/ProcessMetadata"
                            or "Task/Media/HEVC/CoordinateEncoding")
                        {
                            checks[key] = new(false, "Disabled outside a verified workload hold");
                            if (taskHolds == null)
                            {
                                taskHolds = new();
                                try { taskHolds = ReadTaskHolds(); }
                                catch (Exception ex) when (ex is IOException or JsonException or System.ComponentModel.Win32Exception or InvalidOperationException)
                                {
                                    checks[key] = new(false, "Cannot verify workload hold: " + ex.GetType().Name);
                                }
                            }
                            if (taskHolds.TryGetValue(path, out string? mode))
                                checks[key] = new(true, "HLV workload hold: " + mode);
                        }
                        continue;
                    }
                    if (key is "Task/Monitoring/Notifications/RunServiceAPI" or "Task/Monitoring/Notifications/RunServiceBridge")
                    {
                        bool api = key.EndsWith("RunServiceAPI");
                        CheckNotification(key, api ? 8718 : 8719, api ? apiStatus : bridgeStatus, api || apiStatus == "ok", state, () => task.Run(null));
                        continue;
                    }
                    if (key == "Task/AI/StartDocsMCPServer")
                    {
                        bool occupied = !docsReady && IPGlobalProperties.GetIPGlobalProperties().GetActiveTcpListeners().Any(p => p.Port == 6280);
                        checks[key] = new(docsReady && state == 4, docsReady ? state == 4 ? "Docs MCP responding" : "Docs MCP running outside its task" :
                            occupied ? "Unexpected Docs MCP response on TCP 6280" : "Docs MCP missing on TCP 6280");
                        Recover(key, docsReady || occupied || state != 3, () => task.Run(null));
                        continue;
                    }
                    bool resident = restartTasks.Contains(path);
                    bool running = state == 4;
                    bool shouldRun = resident || key is "Task/Applications/PterodactylIPv6" or "Task/Applications/AWAC/StartController" or "Task/System/Hardware/StartOpenRGB";
                    bool ok = running || state == 2 || (!shouldRun && state == 3 && result is 0 or 267011);
                    checks[key] = new(ok, running ? "Running" : state == 2 ? "Queued" : shouldRun && result == 0 ? Path.GetFileName(path) + " stopped unexpectedly after a clean exit" : result == 267011 ? "Never run" : result == 0 ? "Last exit 0" : FailureDetail(path, result, (DateTime)task.LastRunTime));
                    if (running && key == "Task/Applications/PterodactylIPv6")
                        checks[key] = GameRelayStatus(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                            "Pterodactyl-network.json"), new DateTimeOffset((DateTime)task.LastRunTime), DateTimeOffset.UtcNow);
                    if (running && key == "Task/Applications/AWAC/StartController")
                        checks[key] = ControllerProgress(@"C:\Program Files\HomeLab\AWAC\Controller\state",
                            ((DateTime)task.LastRunTime).ToUniversalTime(), DateTime.UtcNow);
                    if (running && key == "Task/System/Hardware/StartOpenRGB")
                    {
                        try
                        {
                            var servers = Process.GetProcessesByName("OpenRGB");
                            foreach (var server in servers) server.Dispose();
                            checks[key] = LightingStatus(DateTime.Now - (DateTime)task.LastRunTime, servers.Length,
                                IPGlobalProperties.GetIPGlobalProperties().GetActiveTcpListeners());
                        }
                        catch (Exception ex) { checks[key] = new(false, "OpenRGB status unavailable: " + ex.GetType().Name); }
                    }
                    if (ok && state == 3 && Overdue(task)) checks[key] = new(false, "Missed at least two scheduled runs");
                    if (state == 3 && retryProbes.Contains(path))
                        RetryProbe(key, (DateTime)task.LastRunTime, () => task.Run(null));
                    if (resident && state == 3) Recover(key, false, () => task.Run(null));
                    else misses.Remove(key);
                }
                catch (COMException) { checks["Host/Task access"] = new(false, "Task unavailable"); }
                finally { Marshal.ReleaseComObject(task); }
            }
            foreach (dynamic child in folder.GetFolders(0)) Visit(child);
        }
        finally { Marshal.ReleaseComObject(folder); }
    }

    static (Check Status, bool Orphaned) CollectorStatus(string folder, IPEndPoint[] listeners)
    {
        // A normal shutdown removes the session. Only a dead registered process warrants a retry.
        try
        {
            using var registration = JsonDocument.Parse(File.ReadAllBytes(Path.Combine(folder, "session.json")));
            int pid = registration.RootElement.GetProperty("pid").GetInt32();
            int port = registration.RootElement.GetProperty("port").GetInt32();
            if (pid <= 0 || port is <= 0 or > 65535) throw new InvalidDataException();
            Process collector;
            try { collector = Process.GetProcessById(pid); }
            catch (ArgumentException) { return (new(false, "HLV collector exited without closing its session"), true); }
            using (collector)
            using (var current = Process.GetCurrentProcess())
            {
                if (collector.SessionId != current.SessionId || collector.ProcessName is not ("HLV.Collector" or "python" or "pythonw"))
                    return (new(false, "HLV collector session identity changed"), false);
            }
            if (!listeners.Any(p => p.Port == port && p.Address.Equals(IPAddress.Loopback)))
                return (new(false, "HLV collector missing loopback listener on TCP " + port), false);
            return (new(true, "HLV collector listening"), false);
        }
        catch (FileNotFoundException) { return (new(false, "HLV collector session closed"), false); }
        catch (Exception ex) { return (new(false, "Cannot verify HLV collector: " + ex.GetType().Name), false); }
    }

    static ProcessStartInfo CollectorStart(string folder)
    {
        using var install = JsonDocument.Parse(File.ReadAllBytes(Path.Combine(folder, "installation.json")));
        var active = install.RootElement.GetProperty("active").GetString();
        if (active == null || !System.Text.RegularExpressions.Regex.IsMatch(active, @"\Arelease-[0-9A-F]{16}\z") ||
            !install.RootElement.GetProperty("programReleases").EnumerateArray().Any(r => r.GetString() == active))
            throw new InvalidDataException();
        // Use the same protected entry as Startup so the release is verified before the collector launches.
        string release = Path.Combine(@"C:\Program Files\HomeLab\HomeLabVisualiser\Application", active);
        return new ProcessStartInfo(@"C:\Program Files\Python313\pythonw.exe") {
            UseShellExecute = false, CreateNoWindow = true, WorkingDirectory = release,
            ArgumentList = { "-B", Path.Combine(release, "server.py"), "--background" }
        };
    }

    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    static extern nint FindWindow(string className, string? title);
    [DllImport("user32.dll")]
    static extern uint GetWindowThreadProcessId(nint window, out int pid);
    [DllImport("user32.dll")]
    static extern bool IsHungAppWindow(nint window);

    static Check PiluneStatus()
    {
        // Its guard and reserved-space helper can outlive the actual taskbar.
        var window = FindWindow("PiluneShell", null);
        if (window == 0 || GetWindowThreadProcessId(window, out int pid) == 0)
            return new(false, "Pilune taskbar window absent");
        try
        {
            using var owner = Process.GetProcessById(pid);
            if (!owner.ProcessName.Equals("pilune", StringComparison.OrdinalIgnoreCase))
                return new(false, "Unexpected Pilune taskbar owner");
            return IsHungAppWindow(window) ? new(false, "Pilune taskbar not responding") : new(true, "Taskbar responding");
        }
        catch (Exception ex) when (ex is ArgumentException or InvalidOperationException or System.ComponentModel.Win32Exception)
        {
            return new(false, "Pilune taskbar owner unavailable: " + ex.GetType().Name);
        }
    }

    static void RestorePressureRecorder()
    {
        using var user = System.Security.Principal.WindowsIdentity.GetCurrent();
        if (new System.Security.Principal.WindowsPrincipal(user).IsInRole(System.Security.Principal.WindowsBuiltInRole.Administrator)) return;
        const string name = "AWACPressureRecorder";
        const string explorer = @"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run";
        using var run = Microsoft.Win32.Registry.CurrentUser.OpenSubKey(@"Software\Microsoft\Windows\CurrentVersion\Run");
        using var approved = Microsoft.Win32.Registry.CurrentUser.OpenSubKey(explorer);
        string file = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
            "AWAC", "AWAC.PressureRecorder.exe");
        var approval = approved?.GetValue(name);
        if (run?.GetValue(name) as string != $"\"{file}\"" ||
            approval != null && (approval is not byte[] flags || flags.Length == 0 || flags[0] != 2)) return;
        var running = Process.GetProcessesByName("AWAC.PressureRecorder");
        foreach (var process in running) process.Dispose();
        if (running.Length != 0) return;
        using var child = Process.Start(new ProcessStartInfo(file) {
            WorkingDirectory = Path.GetDirectoryName(file)!, UseShellExecute = false, CreateNoWindow = true
        });
    }

    static Check PressureSample(string path, DateTimeOffset now)
    {
        try
        {
            using var file = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.ReadWrite | FileShare.Delete);
            // Check a complete sample even if the recorder is appending the next one.
            Span<byte> tail = stackalloc byte[8192];
            long length = file.Length;
            tail = tail[..(int)Math.Min(length, tail.Length)];
            file.Position = length - tail.Length;
            file.ReadExactly(tail);
            int end = tail.LastIndexOf((byte)'\n');
            if (end < 0) return new(false, "No complete AWAC pressure sample");
            var line = tail[..end];
            line = line[(line.LastIndexOf((byte)'\n') + 1)..];
            using var doc = JsonDocument.Parse(line.ToArray());
            var sample = doc.RootElement;
            if (sample.ValueKind != JsonValueKind.Object || sample.TryGetProperty("error", out _) ||
                !sample.TryGetProperty("host", out var host) || host.ValueKind != JsonValueKind.Object ||
                !host.TryGetProperty("Available MBytes", out var ram) || ram.ValueKind != JsonValueKind.Number ||
                !sample.TryGetProperty("utc", out var stamp) || stamp.ValueKind != JsonValueKind.String ||
                !stamp.TryGetDateTimeOffset(out var time))
                return new(false, "Invalid AWAC pressure sample. Check PressureLogs/host.jsonl");
            double age = (now - time).TotalSeconds;
            return new(age is >= -5 and <= 90, $"AWAC pressure sample age {age:F0}s");
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException or JsonException)
        {
            return new(false, "AWAC pressure log unavailable: " + ex.GetType().Name);
        }
    }

    void PreviewPrism()
    {
        // Only the session owner knows whether Prism exited normally and whether its watcher is alive.
        string[] keys = { "Host/Watch-Prism", "Task/Monitoring/RecoverPrism" };
        foreach (var key in keys) checks[key] = new(false, "No recent HLV session check");
        try
        {
            using var statusFile = JsonDocument.Parse(File.ReadAllBytes(Path.Combine(root, "status.json")));
            var snapshot = statusFile.RootElement;
            if (!snapshot.TryGetProperty("at", out var at) || !at.TryGetDateTimeOffset(out var time) ||
                (DateTimeOffset.UtcNow - time).TotalSeconds is < 0 or >= 120 ||
                !snapshot.TryGetProperty("checks", out var results)) return;
            foreach (var key in keys)
                if (results.TryGetProperty(key, out var item) && item.TryGetProperty("Up", out var up) &&
                    item.TryGetProperty("Detail", out var detail))
                    checks[key] = new(up.GetBoolean(), "Session: " + detail.GetString());
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException or JsonException or InvalidOperationException)
        {
            foreach (var key in keys) checks[key] = new(false, "HLV session snapshot unavailable: " + ex.GetType().Name);
        }
    }

    void Hosts()
    {
        var listeners = IPGlobalProperties.GetIPGlobalProperties().GetActiveTcpListeners();
        var ports = listeners.Select(p => p.Port).ToHashSet();
        var retired = checks.Keys.Where(k => k.StartsWith("Task/Media/HEVC/Retire-")).ToArray();
        int failed = retired.Count(k => !checks[k].Up);
        if (failed != 0 || UnavailableSource("Host/HEVC retirement jobs") == null)
            checks["Host/HEVC retirement jobs"] = new(failed == 0, failed + " failed of " + retired.Length);
        foreach (var key in retired) checks.Remove(key);
        checks["Host/Pilune"] = PiluneStatus();
        checks["Host/AWAC pressure recorder"] = PressureSample(
            Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "AWAC", "PressureLogs", "host.jsonl"),
            DateTimeOffset.UtcNow);
        if (session != null)
            Recover("Host/AWAC pressure recorder", checks["Host/AWAC pressure recorder"].Up, RestorePressureRecorder);
        var status = display?.Status;
        checks["Host/Monitor Remote"] = new(ports.Contains(28896) && status is null or "Ready",
            status == null ? "TCP 28896" : "Home Link display: " + status);
        foreach (var (name, port) in new[] { ("OpenCode", 28894), ("OpenClaw", 18789) })
            checks["Host/" + name] = new(ports.Contains(port), "TCP " + port);
        foreach (string name in new[] { "HLV", "AWAC", "openskydive", "Watch-Prism", "jellyfin" })
        {
            if (name == "Watch-Prism" && session != null) continue;
            var processes = Process.GetProcessesByName(name);
            bool up = processes.Length != 0;
            foreach (var p in processes) p.Dispose();
            string key = "Host/" + name;
            checks[key] = new(up, up ? "Running" : "Absent");
            if (name == "HLV")
            {
                var folder = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "HomelabVisualizer");
                var (collector, orphaned) = CollectorStatus(folder, listeners);
                checks[key] = new(up && collector.Up, (up ? "Desktop running; " : "Desktop absent; ") + collector.Detail);
                Recover(key, !orphaned, () => {
                    var start = CollectorStart(folder);
                    if (!File.Exists(Path.Combine(start.WorkingDirectory, "HLV.Collector.exe"))) throw new FileNotFoundException();
                    if (!File.Exists(Path.Combine(folder, "session.json"))) return;
                    using var child = Process.Start(start);
                });
            }
            else if (name == "openskydive")
                Recover(key, up || !checks["Host/Assistant router"].Up, () => {
                    using var child = Process.Start(new ProcessStartInfo(@"C:\Program Files\PowerShell\7\pwsh.exe") {
                        UseShellExecute = false, CreateNoWindow = true,
                        ArgumentList = { "-NoProfile", "-NonInteractive", "-File", @"D:\Projects\Assistant\desktop\desktop.ps1" }
                    });
                });
        }
        if (session != null)
        {
            var prism = session.PrismApplication();
            var recovery = session.PrismRecovery();
            var editor = session.EditorState;
            checks["Host/Watch-Prism"] = new(prism.Up, prism.Detail);
            checks["Task/Monitoring/RecoverPrism"] = new(recovery.Up, recovery.Detail);
            checks["Host/OpenCode"] = new(ports.Contains(28894) && (editor.StartsWith("Responding") ||
                editor == "Waiting for idle session"), "HLV: " + editor);
        }
        else if (once && SessionRecovery.SessionRunning()) PreviewPrism();
        foreach (string drive in new[] { "C", "D" })
        {
            var disk = new DriveInfo(drive);
            checks["Host/" + drive + " free space"] = new(disk.AvailableFreeSpace > 10L << 30, (disk.AvailableFreeSpace >> 30) + " GiB free");
        }
    }

    static async Task<string> Docker(CancellationToken token, params string[] args)
    {
        var info = new ProcessStartInfo(docker) { UseShellExecute = false, CreateNoWindow = true, RedirectStandardOutput = true, RedirectStandardError = true };
        info.ArgumentList.Add("--context");
        info.ArgumentList.Add("desktop-linux");
        foreach (var arg in args) info.ArgumentList.Add(arg);
        using var child = Process.Start(info)!;
        using var timeout = CancellationTokenSource.CreateLinkedTokenSource(token);
        timeout.CancelAfter(TimeSpan.FromSeconds(12));
        var output = child.StandardOutput.ReadToEndAsync(timeout.Token);
        var error = child.StandardError.ReadToEndAsync(timeout.Token);
        try { await child.WaitForExitAsync(timeout.Token); }
        catch (OperationCanceledException) { if (!child.HasExited) child.Kill(); throw; }
        await error;
        if (child.ExitCode != 0) throw new InvalidOperationException("Docker command failed");
        return await output;
    }

    async Task<bool> ExpectedProxyStandby(CancellationToken token)
    {
        try
        {
            using var response = await http.GetAsync("http://127.0.0.1:9010/health", token);
            if (response.StatusCode != System.Net.HttpStatusCode.ServiceUnavailable) return false;
            using var body = JsonDocument.Parse(await response.Content.ReadAsStringAsync(token));
            return body.RootElement.TryGetProperty("error", out var error) &&
                error.GetString() == "[Errno -2] Name or service not known";
        }
        catch (Exception) when (!token.IsCancellationRequested) { return false; }
    }

    // The game control plane and server processes use Wings CPU policy only.
    static bool CanPause(string[] row) => row[5] == "" && !Critical(row[1]);

    static bool Critical(string name) =>
        name.StartsWith("pterodactyl-", StringComparison.Ordinal) ||
        name.StartsWith("nextcloud-aio-", StringComparison.Ordinal) ||
        name.StartsWith("artex-", StringComparison.Ordinal) ||
        name.StartsWith("databases-", StringComparison.Ordinal) ||
        name.StartsWith("local-whispersubs-", StringComparison.Ordinal) ||
        name is "local-uptime-kuma" or "wud" or "wud-test-discord-watcher" or "ollama" or "ollama-cpu" or
            "awac-gateway" or "open-webui" or "local-pocketrisu" or "private-coredns" or "local-nginx-proxy-manager" or
            // These services also have independent HTTP, TCP or collector probes.
            "photoprism" or "seerr" or "local-audiobookshelf" or "kavita" or "local-interactsh" or
            "photoprism-mariadb" or "local-sonarr" or "local-radarr" or "local-lidarr" or "local-prowlarr" or
            "qbittorrent" or "rustdesk-hbbs" or "rustdesk-hbbr";

    static (bool? Gaming, bool Reserved) ReadPressure()
    {
        try
        {
            using var sample = JsonDocument.Parse(File.ReadAllText(Path.Combine(Path.GetDirectoryName(receipt)!, "gaming-pressure.json")));
            var data = sample.RootElement;
            long age = DateTimeOffset.UtcNow.ToUnixTimeSeconds() - data.GetProperty("at").GetInt64();
            if (age is < 0 or >= 360) return default;
            bool? playing = data.TryGetProperty("gaming", out var game) && game.ValueKind is JsonValueKind.True or JsonValueKind.False
                ? game.GetBoolean() : null;
            // A pressure hold or handoff keeps Whisper paused even after the large model exits.
            bool reserved = age <= 150 && playing.HasValue && data.TryGetProperty("large", out var large) &&
                large.ValueKind is (JsonValueKind.True or JsonValueKind.False) &&
                data.TryGetProperty("stage", out var stage) && stage.ValueKind == JsonValueKind.String && stage.GetString() == "Whisper paused";
            return (playing, reserved);
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException or JsonException or InvalidOperationException or KeyNotFoundException or FormatException)
        {
            return default;
        }
    }

    async Task Containers(bool? large, bool gaming, bool? pause, CancellationToken token)
    {
        var rows = (await Docker(token, "ps", "-a", "--no-trunc", "--format",
            "{{.ID}}|{{.Names}}|{{.State}}|{{.Status}}|{{.Label \"hlv.pause-on-ai\"}}|{{if and (eq (.Label \"Service\") \"Pterodactyl\") (eq (.Label \"ContainerType\") \"server_process\")}}{{.Networks}}{{end}}"))
            .Split('\n', StringSplitOptions.RemoveEmptyEntries).Select(s => s.Trim().Split('|')).ToArray();
        if (rows.Length == 0 || rows.Any(r => r.Length != 6)) throw new InvalidDataException();
        if (wingsManaged && (once || File.Exists(Path.Combine(root, "maintenance.flag"))))
            checks[WingsPolicy.Monitor] = new(true, once ? "Preview only" : "HLV maintenance hold");
        else if (wingsManaged && checks["Host/Windows tasks"].Up)
        {
            try
            {
                var fileName = Path.Combine(root, "wings-cpu.json");
                var ids = File.Exists(fileName)
                    ? JsonSerializer.Deserialize<HashSet<string>>(File.ReadAllText(fileName)) ?? throw new InvalidDataException("Unreadable Wings CPU ledger")
                    : new HashSet<string>();
                using var deadline = CancellationTokenSource.CreateLinkedTokenSource(token);
                deadline.CancelAfter(TimeSpan.FromSeconds(10));
                var detail = await WingsPolicy.Apply(rows, checks["Host/Assistant router"].Up ? gaming : ReadPressure().Gaming, ids,
                    () => Save("wings-cpu.json", ids), args => Docker(deadline.Token, args), deadline.Token);
                checks[WingsPolicy.Monitor] = new(true, detail);
            }
            catch (Exception ex) when (!token.IsCancellationRequested)
            {
                checks[WingsPolicy.Monitor] = new(false, ex is InvalidDataException ? ex.Message : "Wings CPU policy: " + ex.GetType().Name);
            }
        }
        var options = Path.Combine(root, "pause-on-ai.txt");
        var eligible = rows.Where(r => r[4] == "" && CanPause(r)).Select(r => r[1]).ToHashSet(StringComparer.Ordinal);
        var selected = new HashSet<string>(StringComparer.Ordinal);
        bool optionsReady = true;
        try
        {
            if (File.Exists(options)) selected.UnionWith(File.ReadLines(options).Where(eligible.Contains));
            if (!once)
            {
                var list = Path.Combine(root, "pause-candidates.txt");
                var names = eligible.Order(StringComparer.Ordinal).ToArray();
                if (!File.Exists(list) || !names.SequenceEqual(File.ReadLines(list)))
                {
                    File.WriteAllLines(list + ".new", names);
                    File.Move(list + ".new", list, true);
                }
            }
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException)
        {
            optionsReady = false;
        }
        var file = Path.Combine(root, "paused.json");
        HashSet<string> owned = new();
        bool ledgerReady = true;
        try
        {
            if (File.Exists(file))
                owned = JsonSerializer.Deserialize<HashSet<string>>(File.ReadAllText(file)) ?? throw new JsonException();
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException or JsonException)
        {
            // Keep monitoring the fleet without changing containers or overwriting ownership evidence.
            ledgerReady = false;
        }
        var worker = rows.FirstOrDefault(r => r[1] == "local-whispersubs-gpu-worker");
        bool held = false;
        if (worker != null && worker[2] == "exited" && worker[3].StartsWith("Exited (0)") &&
            File.Exists(receipt) && (large == true || gaming || ReadPressure().Reserved))
        {
            try
            {
                using var state = JsonDocument.Parse(File.ReadAllText(receipt));
                held = state.RootElement.GetProperty("worker").GetString() == worker[0] &&
                    state.RootElement.GetProperty("monitors").Deserialize<int[]>() is [110, 111];
            }
            catch (Exception ex) when (ex is IOException or UnauthorizedAccessException or JsonException or InvalidOperationException or KeyNotFoundException)
            {
                // A missing or malformed receipt must not suppress unrelated Docker checks.
                held = false;
            }
        }
        if (!once && ledgerReady && owned.RemoveWhere(id => !rows.Any(row => row[0] == id)) != 0)
            Save("paused.json", owned);
        foreach (var row in rows)
        {
            var (id, name, state, status) = (row[0], row[1], row[2], row[3]);
            bool healthy = state == "running" && !status.Contains("(unhealthy)");
            bool idle = (name is "nextcloud-aio-borgbackup" or "nextcloud-aio-watchtower") &&
                (state == "created" || status.StartsWith("Exited (0)"));
            bool standby = held && (name == "local-whispersubs-gpu-worker" || name == "local-whispersubs-chunk-proxy" &&
                state == "running" && status.Contains("(unhealthy)") && await ExpectedProxyStandby(token));
            bool ours = state == "paused" && owned.Contains(id);
            string key = "Docker/" + name;
            checks[key] = new(healthy || idle || standby || ours, standby ? "AWAC hold: " + status : ours ? "HLV hold: " + status : idle ? "On demand: " + status : status);
            bool optedIn = CanPause(row) && (row[4] == "true" || selected.Contains(name));
            if (once || !ledgerReady || !optionsReady || File.Exists(Path.Combine(root, "maintenance.flag"))) continue;
            if (!owned.Contains(id) && (!optedIn || pause != true)) continue;
            try
            {
                if (state != "paused" && owned.Remove(id)) Save("paused.json", owned);
                if (pause == true && optedIn && healthy && !owned.Contains(id) && !status.Contains("(health: starting)"))
                {
                    await Docker(token, "pause", id);
                    owned.Add(id);
                    try { Save("paused.json", owned); }
                    catch
                    {
                        await Docker(token, "unpause", id);
                        owned.Remove(id);
                        throw;
                    }
                }
                else if (ours && (!optedIn || pause == false))
                {
                    await Docker(token, "unpause", id);
                    owned.Remove(id);
                    Save("paused.json", owned);
                }
            }
            catch (Exception ex) { checks[key] = new(false, "Mode change failed: " + ex.GetType().Name); }
        }
        checks["Host/Docker inventory"] = new(ledgerReady && optionsReady, rows.Length + (!ledgerReady ? " containers, pause ownership unreadable" : !optionsReady ? " containers, AI preferences unreadable" : " containers"));
    }

    string? UnavailableSource(string key)
    {
        string? source = key switch
        {
            "Host/HEVC retirement jobs" or "Host/SSD write audit" or "Host/Steam startup" or "Host/LabMCP" => "Windows tasks",
            _ when key.StartsWith("Docker/") => "Docker inventory",
            _ when key.StartsWith("Service/") => "Windows services",
            _ when key.StartsWith("Task/") => "Windows tasks",
            _ when key.StartsWith("Host/") => "Host processes",
            _ => null
        };
        if (source == "Windows tasks" && checks.ContainsKey("Host/Task access")) return "Task access";
        return source != null && checks.TryGetValue("Host/" + source, out var result) && !result.Up ? source : null;
    }

    void CompleteInventory(IEnumerable<string> known, HashSet<string> deferred)
    {
        foreach (var key in known)
        {
            if (key == "Host/New inventory" || checks.ContainsKey(key)) continue;
            string? source = UnavailableSource(key);
            checks[key] = new(false, source == null ? "No longer in inventory" : source + " unavailable. State unknown");
            // Report the source failure now. Do not invent a fresh heartbeat for its unseen children.
            if (source != null && sent.TryGetValue(key, out var last) && last.Up &&
                DateTime.UtcNow - last.Sent < TimeSpan.FromMinutes(4)) deferred.Add(key);
        }
    }

    async Task<bool> Push(string key, string value, CancellationToken token)
    {
        var check = checks.GetValueOrDefault(key, new Check(false, "No longer in inventory"));
        if (check.Up && sent.TryGetValue(key, out var last) && last.Up &&
            (!key.StartsWith("Task/", StringComparison.Ordinal) || last.Detail == check.Detail) &&
            DateTime.UtcNow - last.Sent < TimeSpan.FromMinutes(3)) return true;
        try
        {
            var url = "http://127.0.0.1:4301/api/push/" + Uri.EscapeDataString(value)
                + "?status=" + (check.Up ? "up" : "down") + "&msg=" + Uri.EscapeDataString(check.Detail);
            using var reply = JsonDocument.Parse(await http.GetStringAsync(url, token));
            if (reply.RootElement.GetProperty("ok").GetBoolean())
            {
                sent[key] = (check.Up, check.Detail, DateTime.UtcNow);
                return true;
            }
        }
        catch (Exception) when (!token.IsCancellationRequested) { }
        sent.TryRemove(key, out _);
        return false;
    }

    async Task Publish(Dictionary<string,string>? feeds, CancellationToken token)
    {
        var deferred = new HashSet<string>();
        const string discovery = "Host/New inventory";
        const string health = "Host/HLV Coordinator";
        var map = JsonSerializer.Deserialize<Dictionary<string,string>>(File.ReadAllText(Path.Combine(root, "push.json")))
            ?? throw new InvalidDataException();
        // Never deliver an otherwise valid check to another monitor after a token rotation or swap.
        var invalid = map.GroupBy(pair => pair.Value)
            .Where(group => string.IsNullOrWhiteSpace(group.Key) || group.Count() != 1)
            .SelectMany(group => group.Select(pair => pair.Key))
            .Concat(map.Where(p => feeds != null && feeds.GetValueOrDefault(p.Key) != p.Value).Select(p => p.Key))
            .Distinct().ToArray();
        foreach (var key in invalid)
        {
            map.Remove(key);
            sent.TryRemove(key, out _);
        }
        try
        {
            var known = JsonSerializer.Deserialize<string[]>(File.ReadAllText(Path.Combine(root, "inventory.json")))
                ?? throw new InvalidDataException();
            CompleteInventory(known, deferred);
            var extra = checks.Keys.Except(known).Order().ToArray();
            var down = extra.Where(k => !checks[k].Up).ToArray();
            checks[discovery] = new(down.Length == 0, extra.Length == 0 ? "All checks mapped" :
                down.Length == 0 ? "New: " + string.Join(", ", extra.Take(4)) :
                $"Failed ({down.Length}): " + string.Join(", ", down.Take(3).Select(k => k + " · " + checks[k].Detail)));
            if (invalid.Length != 0 || !map.ContainsKey(health) || !map.ContainsKey(discovery) ||
                map.Keys.Except(known).Any() || (feeds != null && feeds.Count != map.Count))
            {
                var affected = invalid.Concat(feeds?.Keys.Except(map.Keys) ?? Enumerable.Empty<string>())
                    .Concat(map.Keys.Except(known)).Concat(new[] { health, discovery }.Where(k => !map.ContainsKey(k)))
                    .Distinct().Order().Take(3);
                checks[discovery] = checks[health] = new(false, "Kuma mapping drift: " + string.Join(", ", affected));
            }
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException or JsonException or InvalidDataException)
        {
            checks[discovery] = checks[health] = new(false, "Kuma inventory unavailable");
        }
        foreach (var key in deferred) map.Remove(key);
        map.Remove(health, out var self);
        var failures = new System.Collections.Concurrent.ConcurrentBag<string>();
        using var batch = CancellationTokenSource.CreateLinkedTokenSource(token);
        batch.CancelAfter(TimeSpan.FromSeconds(25));
        try
        {
            await Parallel.ForEachAsync(map, new ParallelOptions { MaxDegreeOfParallelism = 4, CancellationToken = batch.Token }, async (item, ct) =>
            {
                if (!await Push(item.Key, item.Value, ct)) failures.Add(item.Key);
            });
            if (!failures.IsEmpty) checks[health] = new(false, failures.Count + " unacknowledged pushes: " + string.Join(", ", failures.Order().Take(3)));
        }
        catch (OperationCanceledException) when (!token.IsCancellationRequested)
        {
            checks[health] = new(false, "Kuma batch deadline exceeded");
        }
        // Reserve the last five seconds for our own result, after the other feeds acknowledge.
        if (self != null && !await Push(health, self, token))
            checks[health] = new(false, "Coordinator push not acknowledged");
    }
}
