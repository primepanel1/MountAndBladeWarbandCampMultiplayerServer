// The setup file itself: unpacks what is inside it to a temporary folder,
// opens the setup window there and cleans up. Built by build_installer.py.
using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.IO.Compression;
using System.Reflection;
using System.Threading;
using System.Windows.Forms;

static class Setup
{
    [STAThread]
    static int Main(string[] args)
    {
        string dir = Path.Combine(Path.GetTempPath(), "WarOfRealmsSetup-" + Guid.NewGuid().ToString("N").Substring(0, 8));
        Application.EnableVisualStyles();
        Exception error = null;
        var bar = new ProgressBar { Dock = DockStyle.Fill };
        var form = new Form {
            Text = "War Of Realms", ClientSize = new Size(380, 34), Padding = new Padding(6),
            FormBorderStyle = FormBorderStyle.FixedDialog, StartPosition = FormStartPosition.CenterScreen,
            MaximizeBox = false, ControlBox = false
        };
        form.Controls.Add(bar);
        form.Shown += delegate {
            new Thread(delegate () {
                try { Unpack(dir, p => form.BeginInvoke((Action)(() => bar.Value = p))); }
                catch (Exception e) { error = e; }
                form.BeginInvoke((Action)form.Close);
            }).Start();
        };
        Application.Run(form);
        int code = 1;
        try
        {
            if (error != null) throw error;
            // "--run script args" is for automatic tests: no window
            bool run = args.Length > 1 && args[0] == "--run";
            string rest = "";
            for (int i = 2; i < args.Length; i++) rest += " \"" + args[i] + "\"";
            var info = new ProcessStartInfo(Path.Combine(dir, "python", run ? "python.exe" : "pythonw.exe"),
                "\"" + Path.Combine(dir, "installer", run ? args[1] : "setup_gui.py") + "\"" + rest) {
                UseShellExecute = false, WorkingDirectory = dir
            };
            info.EnvironmentVariables.Remove("PYTHONHOME");
            info.EnvironmentVariables.Remove("PYTHONPATH");
            info.EnvironmentVariables["PYTHONDONTWRITEBYTECODE"] = "1";
            using (var p = Process.Start(info)) { p.WaitForExit(); code = p.ExitCode; }
        }
        catch (Exception e)
        {
            MessageBox.Show(e.Message, "War Of Realms", MessageBoxButtons.OK, MessageBoxIcon.Error);
        }
        for (int i = 0; i < 5; i++)
        {
            try { if (Directory.Exists(dir)) Directory.Delete(dir, true); break; }
            catch (Exception) { Thread.Sleep(500); }
        }
        return code;
    }

    static void Unpack(string dir, Action<int> progress)
    {
        string root = Path.GetFullPath(dir) + Path.DirectorySeparatorChar;
        using (Stream data = Assembly.GetExecutingAssembly().GetManifestResourceStream("payload.zip"))
        using (var zip = new ZipArchive(data, ZipArchiveMode.Read))
        {
            int done = 0;
            foreach (ZipArchiveEntry entry in zip.Entries)
            {
                string path = Path.GetFullPath(Path.Combine(dir, entry.FullName));
                if (!path.StartsWith(root, StringComparison.OrdinalIgnoreCase)) throw new IOException(entry.FullName);
                Directory.CreateDirectory(Path.GetDirectoryName(path));
                if (!entry.FullName.EndsWith("/")) entry.ExtractToFile(path, true);
                if (++done % 50 == 0) progress(done * 100 / zip.Entries.Count);
            }
        }
    }
}
