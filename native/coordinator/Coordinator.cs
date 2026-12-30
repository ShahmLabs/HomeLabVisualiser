using System.Diagnostics;
using System.Text.Json;
using System.Net.NetworkInformation;
using System.Runtime.InteropServices;

sealed class Coordinator(SessionRecovery? session = null) : BackgroundService
{
    record Check(bool Up, string Detail);
    readonly Dictionary<string, Check> checks = new();
    readonly System.Collections.Concurrent.ConcurrentDictionary<string,(bool Up, DateTime Sent)> sent = new();
    readonly Dictionary<string, int> misses = new();
    readonly Dictionary<string, DateTime> cooldown = new();
    readonly HttpClient http = new(new HttpClientHandler { UseProxy = false, AllowAutoRedirect = false })
        { Timeout = TimeSpan.FromSeconds(4) };
    static readonly string root = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "HomeLab", "Coordinator");
    static readonly string docker = @"C:\Program Files\Docker\Docker\resources\bin\docker.exe";
    static readonly string receipt = @"C:\ProgramData\HomeLab\AWAC\gaming-whispersubs-pause.json";
    static readonly string[] restartTasks = { @"\HomeLab\Applications\Assistant\StartRouter", @"\HomeLab\Applications\Assistant\StartGateway",
        @"\HomeLab\AI\StartDocsMCPServer", @"\HomeLab\Docker\WUD\StartMobileHost", @"\HomeLab\Applications\AWAC\StartMobileHost" };
    bool once;
    bool previousIdle;

    static (bool Gaming, bool? Large, bool Busy) ReadWorkload(JsonElement data)
    {
        var status = data.GetProperty("status").GetString();
        var speech = data.GetProperty("speech").GetString();
        if (status is not ("up" or "busy") || speech is not ("up" or "busy"))
            throw new InvalidDataException("Invalid router state");
        var model = data.GetProperty("largeModel");
        return (data.GetProperty("gaming").GetBoolean(),
            model.ValueKind == JsonValueKind.Null ? null : model.GetBoolean(),
            status == "busy" || speech == "busy");
    }

    bool? PauseRequest(bool? large, bool busy)
    {
        bool idle = large == false && !busy;
        // Require two consecutive idle polls before releasing an owned pause.
        bool? request = !large.HasValue || (idle && !previousIdle) ? null : !idle;
        previousIdle = idle;
        return request;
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
                bool? large = null;
                bool gaming = false, busy = false;
                try
                {
                    using var reply = JsonDocument.Parse(await http.GetStringAsync("http://127.0.0.1:18791/health", token));
                    (gaming, large, busy) = ReadWorkload(reply.RootElement);
                    checks["Host/Assistant router"] = new(true, busy ? "busy" : "up");
                }
                catch (Exception ex) { checks["Host/Assistant router"] = new(false, ex.GetType().Name); }
                checks["Host/AWAC residency"] = new(large.HasValue, large == true ? "Large model" : large == false ? "Normal" : "Telemetry stale");
                Observe("Windows services", WindowsServices);
                apiReady = await NotificationReady(8718, token);
                bridgeReady = await NotificationReady(8719, token);
                checks["Host/HLV Coordinator"] = new(true, "Inventory and probe retries checked");
                HashSet<string>? feeds = null;
                try { feeds = await ReadProbeFailures(token); }
                catch (Exception ex) {
                    retryProbes.Clear();
                    checks["Host/HLV Coordinator"] = new(false, "Probe check failed: " + ex.GetType().Name);
                }
                Observe("Windows tasks", Tasks);
                Observe("Host processes", Hosts);
                try { await Containers(large, gaming, PauseRequest(large, busy), token); }
                catch (Exception ex) { checks["Host/Docker inventory"] = new(false, ex.GetType().Name); }
                if (preview) checks["Host/New inventory"] = new(true, "Preview");
                else
                {
                    using var budget = CancellationTokenSource.CreateLinkedTokenSource(token);
                    budget.CancelAfter(TimeSpan.FromSeconds(15));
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
                Save(preview ? "preview.json" : "status.json", new { at = DateTime.UtcNow, large, gaming, checks });
            }
            catch (Exception ex) { Save("last-error.json", new { at = DateTime.UtcNow, error = ex.GetType().Name }); }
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
        if (up) { misses.Remove(key); return; }
        misses[key] = misses.GetValueOrDefault(key) + 1;
        if (once || misses[key] < 3 || cooldown.GetValueOrDefault(key) > DateTime.UtcNow ||
            File.Exists(Path.Combine(root, "maintenance.flag"))) return;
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

    bool apiReady, bridgeReady;

    async Task<bool> NotificationReady(int port, CancellationToken token)
    {
        try
        {
            using var reply = JsonDocument.Parse(await http.GetStringAsync($"http://127.0.0.1:{port}/healthz", token));
            return reply.RootElement.GetProperty("status").GetString() == "ok";
        }
        catch (Exception) when (!token.IsCancellationRequested) { return false; }
    }

    void CheckNotification(string key, int port, bool ready, bool dependencyReady, int state, Action start)
    {
        // The scheduled launcher exits before its server. Never start a second copy on an occupied port.
        bool occupied = !ready && IPGlobalProperties.GetIPGlobalProperties().GetActiveTcpListeners().Any(p => p.Port == port);
        checks[key] = new(ready, ready ? "HTTP health OK" : occupied ? "Listener unhealthy" :
            !dependencyReady ? "Waiting for notification API" : "Listener missing");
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

    void SelectProbes(HashSet<int> failed, JsonElement collectors)
    {
        // Only rerun the health publishers. Never replay the jobs they report on.
        if (failed.Contains(118)) retryProbes.Add(@"\HomeLab\Applications\Assistant\CheckHealth");
        if (failed.Contains(86)) retryProbes.Add(@"\HomeLab\AI\Ollama\VerifyInferenceReadiness");
        if (collectors.EnumerateArray().Any(row => failed.Contains(row.GetProperty("monitor_id").GetInt32())))
            retryProbes.Add(@"\HomeLab\Monitoring\Kuma\CollectHealth");
    }

    async Task<HashSet<string>> ReadProbeFailures(CancellationToken token)
    {
        retryProbes.Clear();
        const string query = "SELECT m.id, NULL AS feed FROM monitor m WHERE m.active=1 AND m.type='push' " +
            "AND (SELECT status FROM heartbeat WHERE monitor_id=m.id ORDER BY time DESC,id DESC LIMIT 1) IN (0,2) " +
            "UNION ALL SELECT NULL, substr(description, length('HLV Coordinator / ')+1) FROM monitor " +
            "WHERE active=1 AND type='push' AND description LIKE 'HLV Coordinator / %'";
        var rows = await Docker(token, "exec", "local-uptime-kuma", "sqlite3", "-readonly", "-json", "/app/data/kuma.db", query);
        using var data = JsonDocument.Parse(rows);
        var failed = new HashSet<int>();
        var feeds = new HashSet<string>();
        foreach (var row in data.RootElement.EnumerateArray())
        {
            if (row.GetProperty("feed").GetString() is string key)
            {
                if (!feeds.Add(key)) throw new InvalidDataException("Duplicate coordinator feed");
            }
            else failed.Add(row.GetProperty("id").GetInt32());
        }
        if (failed.Count != 0)
        {
            using var config = JsonDocument.Parse(File.ReadAllBytes(@"D:\Docker\Maintenance\Kuma-Collectors\monitors.json"));
            SelectProbes(failed, config.RootElement.GetProperty("monitors"));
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

    void Tasks()
    {
        dynamic scheduler = Activator.CreateInstance(Type.GetTypeFromProgID("Schedule.Service", true)!)!;
        try
        {
            scheduler.Connect();
            Visit(scheduler.GetFolder(@"\HomeLab"));
        }
        finally { Marshal.ReleaseComObject(scheduler); }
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
                    if (state == 1) continue;
                    string key = "Task" + path.Replace('\\', '/').Substring(8);
                    if (key is "Task/Monitoring/Notifications/RunServiceAPI" or "Task/Monitoring/Notifications/RunServiceBridge")
                    {
                        bool api = key.EndsWith("RunServiceAPI");
                        CheckNotification(key, api ? 8718 : 8719, api ? apiReady : bridgeReady, api || apiReady, state, () => task.Run(null));
                        continue;
                    }
                    bool resident = restartTasks.Contains(path);
                    bool running = state == 4;
                    bool ok = running || state == 2 || (!resident && state == 3 && result is 0 or 267011);
                    checks[key] = new(ok, running ? "Running" : state == 2 ? "Queued" : result == 267011 ? "Never run" : "Last exit " + result);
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

    void Hosts()
    {
        var ports = IPGlobalProperties.GetIPGlobalProperties().GetActiveTcpListeners().Select(p => p.Port).ToHashSet();
        var retired = checks.Keys.Where(k => k.StartsWith("Task/Media/HEVC/Retire-")).ToArray();
        int failed = retired.Count(k => !checks[k].Up);
        checks["Host/HEVC retirement jobs"] = new(failed == 0, failed + " failed of " + retired.Length);
        foreach (var key in retired) checks.Remove(key);
        foreach (var (name, port) in new[] { ("Monitor Remote", 28896), ("OpenCode", 28894), ("OpenClaw", 18789) })
            checks["Host/" + name] = new(ports.Contains(port), "TCP " + port);
        foreach (string name in new[] { "HLV", "AWAC", "openskydive", "Watch-Prism", "jellyfin" })
        {
            var processes = Process.GetProcessesByName(name);
            bool up = processes.Length != 0;
            foreach (var p in processes) p.Dispose();
            string key = "Host/" + name;
            checks[key] = new(up, up ? "Running" : "Absent");
            if (name == "openskydive" && checks["Host/Assistant router"].Up)
                Recover(key, up, () => {
                    using var child = Process.Start(new ProcessStartInfo(@"C:\Program Files\PowerShell\7\pwsh.exe") {
                        UseShellExecute = false, CreateNoWindow = true,
                        ArgumentList = { "-NoProfile", "-NonInteractive", "-File", @"D:\Projects\Assistant\desktop\desktop.ps1" }
                    });
                });
        }
        if (session != null)
        {
            var prism = session.PrismState;
            var editor = session.EditorState;
            checks["Host/Watch-Prism"] = checks["Task/Monitoring/RecoverPrism"] =
                new(prism is "Running" or "Closed normally" or "Maintenance", "HLV: " + prism);
            checks["Host/OpenCode"] = new(ports.Contains(28894) && (editor.StartsWith("Responding") ||
                editor == "Waiting for idle session"), "HLV: " + editor);
        }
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

    async Task Containers(bool? large, bool gaming, bool? pause, CancellationToken token)
    {
        var rows = (await Docker(token, "ps", "-a", "--no-trunc", "--format",
            "{{.ID}}|{{.Names}}|{{.State}}|{{.Status}}|{{.Label \"hlv.pause-on-ai\"}}"))
            .Split('\n', StringSplitOptions.RemoveEmptyEntries).Select(s => s.Trim().Split('|')).ToArray();
        if (rows.Length == 0 || rows.Any(r => r.Length != 5)) throw new InvalidDataException();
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
            File.Exists(receipt) && (large == true || gaming))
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
            if (once || !ledgerReady || row[4] != "true" || !pause.HasValue || File.Exists(Path.Combine(root, "maintenance.flag"))) continue;
            try
            {
                if (state != "paused" && owned.Remove(id)) Save("paused.json", owned);
                if (pause.Value && healthy && !owned.Contains(id) && !status.Contains("(health: starting)"))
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
                else if (!pause.Value && ours)
                {
                    await Docker(token, "unpause", id);
                    owned.Remove(id);
                    Save("paused.json", owned);
                }
            }
            catch (Exception ex) { checks[key] = new(false, "Mode change failed: " + ex.GetType().Name); }
        }
        checks["Host/Docker inventory"] = new(ledgerReady, rows.Length + (ledgerReady ? " containers" : " containers, pause ownership unreadable"));
    }

    async Task<bool> Push(string key, string value, CancellationToken token)
    {
        var check = checks.GetValueOrDefault(key, new Check(false, "No longer in inventory"));
        if (check.Up && sent.TryGetValue(key, out var last) && last.Up &&
            DateTime.UtcNow - last.Sent < TimeSpan.FromMinutes(3)) return true;
        try
        {
            var url = "http://127.0.0.1:4301/api/push/" + Uri.EscapeDataString(value)
                + "?status=" + (check.Up ? "up" : "down") + "&msg=" + Uri.EscapeDataString(check.Detail);
            using var reply = JsonDocument.Parse(await http.GetStringAsync(url, token));
            if (reply.RootElement.GetProperty("ok").GetBoolean())
            {
                sent[key] = (check.Up, DateTime.UtcNow);
                return true;
            }
        }
        catch (Exception) when (!token.IsCancellationRequested) { }
        sent.TryRemove(key, out _);
        return false;
    }

    async Task Publish(HashSet<string>? feeds, CancellationToken token)
    {
        const string discovery = "Host/New inventory";
        const string health = "Host/HLV Coordinator";
        var map = JsonSerializer.Deserialize<Dictionary<string,string>>(File.ReadAllText(Path.Combine(root, "push.json")))
            ?? throw new InvalidDataException();
        var invalid = map.GroupBy(pair => pair.Value)
            .Where(group => string.IsNullOrWhiteSpace(group.Key) || group.Count() != 1)
            .SelectMany(group => group.Select(pair => pair.Key)).ToArray();
        foreach (var key in invalid) map.Remove(key);
        try
        {
            var known = JsonSerializer.Deserialize<string[]>(File.ReadAllText(Path.Combine(root, "inventory.json")))
                ?? throw new InvalidDataException();
            foreach (var key in known)
                if (key != discovery) checks.TryAdd(key, new Check(false, "No longer in inventory"));
            var extra = checks.Keys.Except(known).Order().ToArray();
            var down = extra.Where(k => !checks[k].Up).ToArray();
            checks[discovery] = new(down.Length == 0, extra.Length == 0 ? "All checks mapped" :
                (down.Length == 0 ? "New: " : "Failed: ") + string.Join(", ", (down.Length == 0 ? extra : down).Take(4)));
            if (invalid.Length != 0 || !map.ContainsKey(health) || !map.ContainsKey(discovery) ||
                map.Keys.Except(known).Any() || (feeds != null && !feeds.SetEquals(map.Keys)))
                checks[discovery] = checks[health] = new(false, "Kuma mapping drift");
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException or JsonException or InvalidDataException)
        {
            checks[discovery] = checks[health] = new(false, "Kuma inventory unavailable");
        }
        map.Remove(health, out var self);
        int failures = 0;
        using var batch = CancellationTokenSource.CreateLinkedTokenSource(token);
        batch.CancelAfter(TimeSpan.FromSeconds(12));
        try
        {
            await Parallel.ForEachAsync(map, new ParallelOptions { MaxDegreeOfParallelism = 4, CancellationToken = batch.Token }, async (item, ct) =>
            {
                if (!await Push(item.Key, item.Value, ct)) Interlocked.Increment(ref failures);
            });
            if (failures != 0) checks[health] = new(false, failures + " unacknowledged pushes");
        }
        catch (OperationCanceledException) when (!token.IsCancellationRequested)
        {
            checks[health] = new(false, "Kuma batch deadline exceeded");
        }
        // Reserve the last three seconds for our own result, after the other feeds acknowledge.
        if (self != null && !await Push(health, self, token))
            checks[health] = new(false, "Coordinator push not acknowledged");
    }
}
