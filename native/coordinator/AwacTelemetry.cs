using System.IO.Pipes;
using Microsoft.Win32.SafeHandles;
using System.Runtime.InteropServices;
using System.Security.Principal;
using System.Text.Json;

internal static class AwacTelemetry
{
    [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    static extern SafePipeHandle CreateFileW(string name, uint access, uint share, nint security,
        uint disposition, uint flags, nint template);

    static async Task<NamedPipeClientStream> Connect(CancellationToken token)
    {
        while (true)
        {
            token.ThrowIfCancellationRequested();
            // AWAC grants only 0x12019b, excluding CreateNewInstance. Use overlapped I/O and impersonation.
            var handle = CreateFileW(@"\\.\pipe\AWAC-Telemetry", 0x12019b, 0, 0, 3, 0x40120000, 0);
            if (!handle.IsInvalid) return new NamedPipeClientStream(PipeDirection.InOut, true, true, handle);
            int error = Marshal.GetLastWin32Error();
            handle.Dispose();
            if (error is not (2 or 231)) throw new System.ComponentModel.Win32Exception(error);
            await Task.Delay(50, token);
        }
    }

    public static async Task<bool?> Read(CancellationToken token)
    {
        using var deadline = CancellationTokenSource.CreateLinkedTokenSource(token);
        deadline.CancelAfter(TimeSpan.FromSeconds(4));
        using var pipe = await Connect(deadline.Token);
        if (pipe.GetAccessControl().GetOwner(typeof(SecurityIdentifier)) is not SecurityIdentifier owner ||
            !owner.IsWellKnown(WellKnownSidType.LocalSystemSid))
            throw new UnauthorizedAccessException("Unexpected AWAC pipe owner");

        await pipe.WriteAsync("{\"action\":\"telemetry\"}\n"u8.ToArray(), deadline.Token);
        var buffer = new byte[4096];
        int used = 0;
        while (used < buffer.Length)
        {
            int count = await pipe.ReadAsync(buffer.AsMemory(used), deadline.Token);
            if (count == 0) throw new EndOfStreamException();
            used += count;
            int newline = Array.IndexOf(buffer, (byte)'\n', 0, used);
            if (newline < 0) continue;
            if (newline != used - 1) throw new InvalidDataException("Multiple AWAC frames");
            using var reply = JsonDocument.Parse(buffer.AsMemory(0, used));
            return Classify(reply.RootElement);
        }
        throw new InvalidDataException("Oversized AWAC frame");
    }

    internal static bool? Classify(JsonElement reply)
    {
        if (!reply.GetProperty("ok").GetBoolean()) throw new InvalidDataException("Telemetry rejected");
        var r = reply.GetProperty("result").GetProperty("Native residency");
        var state = r.GetProperty("state").GetString();
        if (state == "failed")
        {
            // Forward known local diagnostics only. Other blockers can contain arbitrary runner output.
            string message = "Model handoff failed";
            if (r.TryGetProperty("stage", out var stage) && stage.ValueKind == JsonValueKind.String &&
                System.Text.RegularExpressions.Regex.IsMatch(stage.GetString()!, @"\A[a-z0-9:_-]{1,48}\z"))
                message += " at " + stage.GetString();
            if (r.TryGetProperty("pressure_hold", out var pressure) && pressure.ValueKind == JsonValueKind.True)
            {
                message += " · memory pressure hold";
                if (r.TryGetProperty("blocker", out var blocker) && blocker.ValueKind == JsonValueKind.String)
                {
                    var match = System.Text.RegularExpressions.Regex.Match(blocker.GetString()!,
                        @"\ALarge model paused at ((?:(?:system RAM|VRAM|commit) [0-9]{1,9} MiB(?:, )?){1,3}) free\.");
                    if (match.Success) message += " at " + match.Groups[1].Value + " free";
                }
            }
            throw new InvalidDataException(message);
        }
        if (r.TryGetProperty("pressure_hold", out var hold) && hold.GetBoolean() &&
            r.TryGetProperty("context", out var context) && context.GetInt32() is 65536 or 131072)
            return true;
        return state switch
        {
            "loaded" => r.GetProperty("profile").GetString() switch
            {
                "large" => true,
                "rp" or "rp-intel" or "normal" => false,
                _ => throw new InvalidDataException("Unknown residency profile")
            },
            "loading" or "recovering" => r.GetProperty("target").GetString() == "large" ? true : null,
            "unloading" => null,
            "unloaded" => false,
            _ => throw new InvalidDataException("Unknown residency state")
        };
    }
}
