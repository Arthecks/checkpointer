// Checkpointer Windows launcher. Compiled by build.py with the .NET Framework 4 csc.exe
// that ships with Windows (C# 5). No network access, no elevation, per-user only.
//
//   Checkpointer.exe                 start the desktop app
//   Checkpointer.exe --install       per-user install (Start menu, Apps & features entry)
//   Checkpointer.exe --uninstall     remove program files, shortcut, entry and Checkpointer's own
//                                    Claude Code integrations; keeps settings and other Claude setup
//   Checkpointer.exe --self-test F   check the bundled runtime and write a report to F
//   Checkpointer.exe --diagnose F    detect Claude Code, Codex and Blender (read-only) into F
//   Checkpointer.exe --claude-statusline   Claude Code status line bridge (stdin -> stdout)
//   Checkpointer.exe --claude-hook         Claude Code StopFailure limit alert (stdin, no output)
//   add --quiet to install/uninstall to skip dialogs
//
// A file name containing "setup" implies --install.
// The runtime is either an "app" folder next to the executable (portable ZIP) or the
// embedded payload, extracted once to %LOCALAPPDATA%\Programs\Checkpointer\runtime\<id>.
using System;
using System.Diagnostics;
using System.IO;
using System.IO.Compression;
using System.Reflection;
using System.Security.Cryptography;
using System.Text;
using System.Threading;
using System.Windows.Forms;
using Microsoft.Win32;

[assembly: AssemblyTitle("Checkpointer")]
[assembly: AssemblyProduct("Checkpointer")]
[assembly: AssemblyDescription("Local safeguards for AI-assisted creative workflows")]
[assembly: AssemblyVersion("0.1.0.1")]
[assembly: AssemblyFileVersion("0.1.0.1")]
[assembly: AssemblyInformationalVersion("0.1.0-alpha.1")]

static class Launcher
{
    const string Name = "Checkpointer";
    const string Version = "0.1.0-alpha.1";
    const string Resource = "payload.zip";

    static string LocalPrograms()
    {
        string test = Environment.GetEnvironmentVariable("CHECKPOINTER_TEST_INSTALL_ROOT");
        if (!string.IsNullOrEmpty(test))
            return Path.Combine(Path.GetFullPath(test), "Programs");
        return Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Programs");
    }

    static string InstallDir() { return Path.Combine(LocalPrograms(), Name); }

    static string StartMenuDir()
    {
        string test = Environment.GetEnvironmentVariable("CHECKPOINTER_TEST_INSTALL_ROOT");
        if (!string.IsNullOrEmpty(test))
            return Path.Combine(Path.GetFullPath(test), "StartMenu");
        return Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Programs));
    }

    static string UninstallKey()
    {
        string test = Environment.GetEnvironmentVariable("CHECKPOINTER_TEST_INSTALL_ROOT");
        return !string.IsNullOrEmpty(test)
            ? @"Software\Checkpointer-Test\Uninstall\Checkpointer"
            : @"Software\Microsoft\Windows\CurrentVersion\Uninstall\Checkpointer";
    }

    static string SelfPath() { return Assembly.GetExecutingAssembly().Location; }

    [STAThread]
    static int Main(string[] args)
    {
        bool quiet = Array.IndexOf(args, "--quiet") >= 0;
        try
        {
            string file = Path.GetFileName(SelfPath()).ToLowerInvariant();
            if (Array.IndexOf(args, "--uninstall") >= 0) return Uninstall(quiet);
            if (Array.IndexOf(args, "--install") >= 0 || file.Contains("setup")) return Install(quiet);
            if (Array.IndexOf(args, "--claude-statusline") >= 0)
                return Bridge("checkpointer_guard.ai.adapters.claude_statusline", "Checkpointer\n");
            if (Array.IndexOf(args, "--claude-hook") >= 0)
                return Bridge("checkpointer_guard.ai.adapters.claude_hook", "");
            int diagnose = Array.IndexOf(args, "--diagnose");
            if (diagnose >= 0) return Report("checkpointer_guard.integrations", diagnose + 1 < args.Length ? args[diagnose + 1] : null);
            int test = Array.IndexOf(args, "--self-test");
            if (test >= 0) return SelfTest(test + 1 < args.Length ? args[test + 1] : null);
            return Run();
        }
        catch (Exception error)
        {
            if (!quiet)
                MessageBox.Show(error.Message, Name, MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 1;
        }
    }

    // ---------- runtime ----------

    static string Runtime()
    {
        string local = Path.Combine(Path.GetDirectoryName(SelfPath()), "app");
        if (File.Exists(Path.Combine(local, "pythonw.exe")))
            return local;
        Stream payload = Assembly.GetExecutingAssembly().GetManifestResourceStream(Resource);
        if (payload == null)
            throw new InvalidOperationException("The runtime is missing. Extract the whole ZIP file and try again.");
        using (payload)
            return Extract(payload);
    }

    static string Extract(Stream payload)
    {
        byte[] data;
        using (MemoryStream copy = new MemoryStream())
        {
            payload.CopyTo(copy);
            data = copy.ToArray();
        }
        string id;
        using (SHA256 sha = SHA256.Create())
            id = BitConverter.ToString(sha.ComputeHash(data)).Replace("-", "").Substring(0, 16).ToLowerInvariant();
        string root = Path.Combine(InstallDir(), "runtime");
        string target = Path.Combine(root, id);
        string marker = Path.Combine(target, ".complete");
        using (Mutex gate = new Mutex(false, @"Local\Checkpointer.Runtime." + id))
        {
            gate.WaitOne();
            try
            {
                if (File.Exists(marker) && File.ReadAllText(marker) == id)
                    return target;
                Directory.CreateDirectory(root);
                string stage = target + ".partial-" + Guid.NewGuid().ToString("N");
                Directory.CreateDirectory(stage);
                string full = Path.GetFullPath(stage) + Path.DirectorySeparatorChar;
                using (ZipArchive zip = new ZipArchive(new MemoryStream(data), ZipArchiveMode.Read))
                {
                    foreach (ZipArchiveEntry entry in zip.Entries)
                    {
                        string path = Path.GetFullPath(Path.Combine(stage, entry.FullName));
                        if (!path.StartsWith(full, StringComparison.OrdinalIgnoreCase))
                            throw new InvalidDataException("Unsafe path in runtime payload");
                        if (entry.FullName.EndsWith("/")) { Directory.CreateDirectory(path); continue; }
                        Directory.CreateDirectory(Path.GetDirectoryName(path));
                        entry.ExtractToFile(path, false);
                    }
                }
                File.WriteAllText(Path.Combine(stage, ".complete"), id);
                if (Directory.Exists(target))
                    Directory.Delete(target, true);
                Directory.Move(stage, target);
                // Best effort: remove runtimes of earlier versions that are not in use.
                foreach (string old in Directory.GetDirectories(root))
                {
                    if (string.Equals(old, target, StringComparison.OrdinalIgnoreCase)) continue;
                    try { Directory.Delete(old, true); } catch (IOException) { } catch (UnauthorizedAccessException) { }
                }
                return target;
            }
            finally { gate.ReleaseMutex(); }
        }
    }

    static ProcessStartInfo Python(string runtime, string arguments)
    {
        return Python(runtime, arguments, "pythonw.exe");
    }

    static ProcessStartInfo Python(string runtime, string arguments, string exe)
    {
        ProcessStartInfo info = new ProcessStartInfo(Path.Combine(runtime, exe), "-I -B " + arguments);
        info.UseShellExecute = false;
        info.WorkingDirectory = runtime;
        // Lets the app offer this exact executable as the Claude Code status line command.
        info.EnvironmentVariables["CHECKPOINTER_LAUNCHER"] = SelfPath();
        foreach (string key in new string[] { "PYTHONHOME", "PYTHONPATH", "PYTHONSTARTUP", "TCL_LIBRARY", "TK_LIBRARY" })
            info.EnvironmentVariables.Remove(key);
        return info;
    }

    static int Run()
    {
        Process.Start(Python(Runtime(), "-m checkpointer_guard.desktop"));
        return 0;
    }

    static int Bridge(string module, string fallback)
    {
        // Claude Code waits for this command: pass stdin through, never show a window, stop after 5 s.
        ProcessStartInfo info = Python(Runtime(), "-m " + module, "python.exe");
        info.CreateNoWindow = true;
        info.RedirectStandardInput = true;
        info.RedirectStandardOutput = true;
        info.RedirectStandardError = true;
        info.StandardOutputEncoding = new UTF8Encoding(false);
        using (Process child = Process.Start(info))
        {
            using (Stream input = Console.OpenStandardInput())
                input.CopyTo(child.StandardInput.BaseStream);
            child.StandardInput.Close();
            child.StandardError.ReadToEndAsync();
            System.Threading.Tasks.Task<string> output = child.StandardOutput.ReadToEndAsync();
            if (!child.WaitForExit(5000))
            {
                try { child.Kill(); } catch (InvalidOperationException) { }
                if (fallback.Length > 0) WriteOut(fallback);
                return 1;
            }
            if (output.Result.Length > 0) WriteOut(output.Result);
            return child.ExitCode;
        }
    }

    static void WriteOut(string text)
    {
        byte[] data = new UTF8Encoding(false).GetBytes(text);
        using (Stream output = Console.OpenStandardOutput())
            output.Write(data, 0, data.Length);
    }

    static int SelfTest(string report)
    {
        return Report("checkpointer_guard.desktop.selftest", report);
    }

    static int Report(string module, string report)
    {
        string runtime = Runtime();
        ProcessStartInfo info = Python(runtime, "-X utf8 -m " + module);
        info.RedirectStandardOutput = true;
        info.RedirectStandardError = true;
        info.StandardOutputEncoding = new UTF8Encoding(false);
        info.StandardErrorEncoding = new UTF8Encoding(false);
        using (Process child = Process.Start(info))
        {
            string output = child.StandardOutput.ReadToEnd() + child.StandardError.ReadToEnd();
            child.WaitForExit();
            // Reports are meant to be shared: name the runtime folder only, never the user's path.
            string text = "launcher " + Version + "\nruntime " + Path.GetFileName(runtime) + "\n" + output + "exit " + child.ExitCode + "\n";
            if (report != null) File.WriteAllText(report, text, new UTF8Encoding(false));
            return child.ExitCode;
        }
    }

    // ---------- install ----------

    static int Install(bool quiet)
    {
        string dir = InstallDir();
        string exe = Path.Combine(dir, Name + ".exe");
        if (!quiet && MessageBox.Show("Install Checkpointer " + Version + " for this Windows user?\n\nLocation: " + dir +
                "\nNo administrator rights are needed. Settings stay in %LOCALAPPDATA%\\Checkpointer.",
                Name, MessageBoxButtons.OKCancel, MessageBoxIcon.Question) != DialogResult.OK)
            return 2;
        Directory.CreateDirectory(dir);
        if (!string.Equals(Path.GetFullPath(SelfPath()), Path.GetFullPath(exe), StringComparison.OrdinalIgnoreCase))
            File.Copy(SelfPath(), exe, true);
        Directory.CreateDirectory(StartMenuDir());
        Shortcut(Path.Combine(StartMenuDir(), Name + ".lnk"), exe, dir);
        using (RegistryKey key = Registry.CurrentUser.CreateSubKey(UninstallKey()))
        {
            key.SetValue("DisplayName", Name);
            key.SetValue("DisplayVersion", Version);
            key.SetValue("Publisher", Name);
            key.SetValue("DisplayIcon", exe + ",0");
            key.SetValue("InstallLocation", dir);
            key.SetValue("UninstallString", "\"" + exe + "\" --uninstall");
            key.SetValue("QuietUninstallString", "\"" + exe + "\" --uninstall --quiet");
            key.SetValue("EstimatedSize", (int)(new FileInfo(exe).Length / 1024) + 30000, RegistryValueKind.DWord);
            key.SetValue("NoModify", 1, RegistryValueKind.DWord);
            key.SetValue("NoRepair", 1, RegistryValueKind.DWord);
        }
        if (!quiet && MessageBox.Show("Checkpointer is installed. Start it now?", Name,
                MessageBoxButtons.YesNo, MessageBoxIcon.Information) == DialogResult.Yes)
            Process.Start(exe);
        return 0;
    }

    static void Shortcut(string link, string target, string folder)
    {
        Type type = Type.GetTypeFromProgID("WScript.Shell");
        object shell = Activator.CreateInstance(type);
        object item = type.InvokeMember("CreateShortcut", BindingFlags.InvokeMethod, null, shell, new object[] { link });
        Type kind = item.GetType();
        kind.InvokeMember("TargetPath", BindingFlags.SetProperty, null, item, new object[] { target });
        kind.InvokeMember("WorkingDirectory", BindingFlags.SetProperty, null, item, new object[] { folder });
        kind.InvokeMember("IconLocation", BindingFlags.SetProperty, null, item, new object[] { target + ",0" });
        kind.InvokeMember("Description", BindingFlags.SetProperty, null, item, new object[] { "Protect your progress" });
        kind.InvokeMember("Save", BindingFlags.InvokeMethod, null, item, null);
    }

    static int Uninstall(bool quiet)
    {
        string dir = InstallDir();
        if (!quiet && MessageBox.Show("Remove Checkpointer from this Windows user?\n\nCheckpointer's Claude Code status line, " +
                "limit alert and mod are removed too. Other Claude settings and skills, your Checkpointer " +
                "settings and your checkpoints are kept.",
                Name, MessageBoxButtons.OKCancel, MessageBoxIcon.Question) != DialogResult.OK)
            return 2;
        string runtime = Path.Combine(dir, "runtime");
        string cleanup = "missing";
        if (Directory.Exists(runtime))
        {
            // Renaming fails while the app still uses the runtime: stop before changing anything.
            string doomed = runtime + ".remove-" + Guid.NewGuid().ToString("N");
            try { Directory.Move(runtime, doomed); }
            catch (Exception error)
            {
                if (!(error is IOException || error is UnauthorizedAccessException)) throw;
                if (!quiet) MessageBox.Show("Close Checkpointer, then try again.", Name, MessageBoxButtons.OK, MessageBoxIcon.Warning);
                return 3;
            }
            cleanup = RemoveClaudeIntegrations(doomed);
            Directory.Delete(doomed, true);
        }
        string link = Path.Combine(StartMenuDir(), Name + ".lnk");
        if (File.Exists(link)) File.Delete(link);
        Registry.CurrentUser.DeleteSubKeyTree(UninstallKey(), false);
        string exe = Path.Combine(dir, Name + ".exe");
        string self = Path.GetFullPath(SelfPath());
        if (string.Equals(self, Path.GetFullPath(exe), StringComparison.OrdinalIgnoreCase))
        {
            // A running executable cannot delete itself: let a short-lived shell finish.
            ProcessStartInfo info = new ProcessStartInfo(Path.Combine(Environment.SystemDirectory, "cmd.exe"),
                "/d /c ping -n 3 127.0.0.1 >nul & del /f /q \"" + exe + "\" & rmdir \"" + dir + "\"");
            info.CreateNoWindow = true;
            info.UseShellExecute = false;
            Process.Start(info);
        }
        else
        {
            if (File.Exists(exe)) File.Delete(exe);
            if (Directory.Exists(dir) && Directory.GetFileSystemEntries(dir).Length == 0) Directory.Delete(dir);
        }
        if (!quiet) MessageBox.Show(cleanup == "failed"
                ? "Checkpointer was removed, but its Claude Code settings could not be cleaned. Remove the " +
                  "Checkpointer status line and StopFailure hook from %USERPROFILE%\\.claude\\settings.json and " +
                  "the folder %USERPROFILE%\\.claude\\skills\\checkpointer-usage yourself."
                : "Checkpointer was removed.", Name, MessageBoxButtons.OK,
                cleanup == "failed" ? MessageBoxIcon.Warning : MessageBoxIcon.Information);
        return 0;
    }

    // Runs checkpointer_guard.uninstall from a runtime under "runtimes". It removes only entries and
    // files Checkpointer added (status line, StopFailure hook, mod) and backs up settings.json first.
    static string RemoveClaudeIntegrations(string runtimes)
    {
        // Test installs never touch the real %USERPROFILE%\.claude unless a test folder is named.
        if (!string.IsNullOrEmpty(Environment.GetEnvironmentVariable("CHECKPOINTER_TEST_INSTALL_ROOT")) &&
            string.IsNullOrEmpty(Environment.GetEnvironmentVariable("CLAUDE_CONFIG_DIR")))
            return "skipped";
        foreach (string runtime in Directory.GetDirectories(runtimes))
        {
            if (!File.Exists(Path.Combine(runtime, "python.exe")) || !File.Exists(Path.Combine(runtime, ".complete")))
                continue;
            ProcessStartInfo info = Python(runtime, "-X utf8 -m checkpointer_guard.uninstall", "python.exe");
            info.CreateNoWindow = true;
            info.RedirectStandardOutput = true;
            info.RedirectStandardError = true;
            using (Process child = Process.Start(info))
            {
                child.StandardOutput.ReadToEndAsync();
                child.StandardError.ReadToEndAsync();
                if (!child.WaitForExit(30000))
                {
                    try { child.Kill(); } catch (InvalidOperationException) { }
                    return "failed";
                }
                return child.ExitCode == 0 ? "ok" : "failed";
            }
        }
        return "missing";
    }
}
