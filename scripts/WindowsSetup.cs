using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.IO.Compression;
using System.Net;
using System.Security.Cryptography;
using System.Threading.Tasks;
using System.Windows.Forms;

[assembly: System.Reflection.AssemblyVersion("0.1.1.0")]
[assembly: System.Reflection.AssemblyProduct("Jarvis for Windows")]

internal sealed class WindowsSetup : Form
{
    const string Release = "https://github.com/awais-akhtar/myjarvis/releases/download/v0.1.1/";
    readonly string home = Path.Combine(Environment.GetFolderPath(
        Environment.SpecialFolder.LocalApplicationData), "Programs", "MyJarvis", "0.1.1");
    readonly Label status = new Label { Left = 24, Top = 82, Width = 470, Height = 70 };
    readonly ProgressBar progress = new ProgressBar { Left = 24, Top = 155, Width = 462 };
    readonly Button install = new Button { Left = 304, Top = 202, Width = 182, Height = 40, Text = "Install and launch" };
    readonly WebClient client = new WebClient();
    bool installing;
    bool closing;

    WindowsSetup()
    {
        Text = "Jarvis 0.1.1   |   Windows x64";
        Font = new Font("Segoe UI", 10);
        ClientSize = new Size(510, 266);
        AutoScaleMode = AutoScaleMode.Dpi;
        StartPosition = FormStartPosition.CenterScreen;
        FormBorderStyle = FormBorderStyle.FixedDialog;
        MaximizeBox = false;
        Controls.Add(new Label { Left = 22, Top = 18, Width = 462, Height = 48,
            Text = "Jarvis  /  Local desktop assistant", Font = new Font("Segoe UI", 18, FontStyle.Bold) });
        Controls.AddRange(new Control[] { status, progress, install });
        status.Text = "Installs Jarvis, Whisper and Qwen vision for this user.\nAllow 6 GB of free space and about 2.3 GB of downloads.\nThe microphone stays off until you select a voice mode.";
        if (File.Exists(Path.Combine(home, "Jarvis.exe"))) install.Text = "Launch Jarvis";
        client.Headers[HttpRequestHeader.UserAgent] = "Jarvis-Windows-Setup/0.1.1";
        client.DownloadProgressChanged += (s, e) => progress.Value = Math.Max(0, Math.Min(100, e.ProgressPercentage));
        install.Click += async (s, e) => await Run();
        FormClosing += (s, e) => {
            if (installing) {
                closing = true;
                e.Cancel = true;
                client.CancelAsync();
                status.Text = "Finishing the current step before closing...";
            }
        };
    }

    async Task Extract(string name, string digest, string staging)
    {
        string file = Path.Combine(AppDomain.CurrentDomain.BaseDirectory, name);
        if (!File.Exists(file)) {
            file = Path.Combine(staging, name);
            status.Text = "Downloading " + name;
            progress.Value = 0;
            string url = name == "Jarvis-Vision.zip"
                ? "https://github.com/awais-akhtar/myjarvis/releases/download/v0.1.0/Jarvis-Vision.zip"
                : Release + name;
            await client.DownloadFileTaskAsync(new Uri(url), file);
        }
        status.Text = "Verifying and extracting " + name;
        progress.Style = ProgressBarStyle.Marquee;
        await Task.Run(() => VerifyAndExtract(file, digest, staging));
        progress.Style = ProgressBarStyle.Blocks;
    }

    static void VerifyAndExtract(string file, string digest, string staging)
    {
        using (var input = File.OpenRead(file))
        using (var hash = SHA256.Create()) {
            if (BitConverter.ToString(hash.ComputeHash(input)).Replace("-", "") != digest)
                throw new InvalidDataException("Checksum mismatch for " + Path.GetFileName(file) + ". Download the original release file again.");
            ZipFile.ExtractToDirectory(file, Path.Combine(staging, "app"));
        }
    }

    static int CheckBundle()
    {
        string staging = Path.Combine(Path.GetTempPath(), "Jarvis-" + Guid.NewGuid().ToString("N"));
        string source = AppDomain.CurrentDomain.BaseDirectory;
        try {
            VerifyAndExtract(Path.Combine(source, "Jarvis-App.zip"), Payload.App, staging);
            VerifyAndExtract(Path.Combine(source, "Jarvis-Vision.zip"), Payload.Vision, staging);
            string folder = Path.Combine(staging, "app");
            using (var child = Process.Start(new ProcessStartInfo(Path.Combine(folder, "Jarvis.exe"),
                    "--self-check --models") { WorkingDirectory = folder })) {
                child.WaitForExit();
                return child.ExitCode;
            }
        } catch (InvalidDataException) { return 2; }
        catch (Exception) { return 1; }
        finally { if (Directory.Exists(staging)) Directory.Delete(staging, true); }
    }

    async Task Run()
    {
        installing = true;
        install.Enabled = false;
        string stage = home + "-" + Guid.NewGuid().ToString("N");
        string exe = Path.Combine(home, "Jarvis.exe");
        try {
            if (!File.Exists(exe)) {
                Directory.CreateDirectory(stage);
                await Extract("Jarvis-App.zip", Payload.App, stage);
                if (closing) return;
                await Extract("Jarvis-Vision.zip", Payload.Vision, stage);
                if (closing) return;
                Directory.Move(Path.Combine(stage, "app"), home);
            }
            string menu = Environment.GetFolderPath(Environment.SpecialFolder.Programs);
            dynamic shell = Activator.CreateInstance(Type.GetTypeFromProgID("WScript.Shell"));
            dynamic link = shell.CreateShortcut(Path.Combine(menu, "Jarvis 0.1.1.lnk"));
            link.TargetPath = exe;
            link.WorkingDirectory = home;
            link.Save();
            Process.Start(new ProcessStartInfo(exe) { WorkingDirectory = home });
            closing = true;
        } catch (Exception error) {
            if (!closing) MessageBox.Show(error.Message, "Jarvis setup", MessageBoxButtons.OK, MessageBoxIcon.Error);
        } finally {
            try { if (Directory.Exists(stage)) Directory.Delete(stage, true); }
            catch (IOException) { status.Text = "Temporary files remain in " + stage; }
            installing = false;
            if (closing) Close();
            else { install.Enabled = true; progress.Style = ProgressBarStyle.Blocks; status.Text = "Setup did not finish. Check your connection and free disk space, then retry."; }
        }
    }

    [STAThread]
    static int Main(string[] args)
    {
        if (args.Length == 1 && args[0] == "--self-check") return CheckBundle();
        ServicePointManager.SecurityProtocol = SecurityProtocolType.Tls12;
        Application.EnableVisualStyles();
        Application.Run(new WindowsSetup());
        return 0;
    }
}
