// The setup file itself: unpacks what is inside it to a temporary folder,
// opens the setup window there and cleans up. Built by build_installer.py.
// Its small window has the colours and fonts of setup_gui.py.
using System;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Drawing.Text;
using System.IO;
using System.IO.Compression;
using System.Reflection;
using System.Runtime.InteropServices;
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
        var form = new Splash();
        form.Shown += delegate {
            new Thread(delegate () {
                try { Unpack(dir, p => form.BeginInvoke((Action)(() => { form.Done = p; form.Invalidate(); }))); }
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

// What is seen while the files are unpacked, a few seconds.
class Splash : Form
{
    public int Done;            // percent
    readonly PrivateFontCollection fonts = new PrivateFontCollection();

    public Splash()
    {
        Text = "War Of Realms";
        ClientSize = new Size(420, 150);
        FormBorderStyle = FormBorderStyle.None;
        StartPosition = FormStartPosition.CenterScreen;
        BackColor = ColorTranslator.FromHtml("#EBE3CE");
        DoubleBuffered = true;
        Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath);
        foreach (string name in new[] { "title.ttf", "text.ttf" })
            using (Stream s = Assembly.GetExecutingAssembly().GetManifestResourceStream(name))
            {
                var data = new byte[s.Length];
                s.Read(data, 0, data.Length);
                IntPtr p = Marshal.AllocCoTaskMem(data.Length);      // GDI+ reads it as long as the program runs
                Marshal.Copy(data, 0, p, data.Length);
                fonts.AddMemoryFont(p, data.Length);
            }
    }

    Font Get(string name, float size)
    {
        foreach (FontFamily f in fonts.Families)
            if (f.Name.StartsWith(name)) return new Font(f, size, FontStyle.Regular, GraphicsUnit.Pixel);
        return new Font("Segoe UI", size, FontStyle.Regular, GraphicsUnit.Pixel);
    }

    protected override void OnPaint(PaintEventArgs e)
    {
        Graphics g = e.Graphics;
        g.TextRenderingHint = TextRenderingHint.AntiAliasGridFit;
        g.SmoothingMode = SmoothingMode.HighQuality;
        bool turkish = System.Globalization.CultureInfo.CurrentCulture.TwoLetterISOLanguageName == "tr";
        using (var title = Get("Cinzel", 24))
        using (var text = Get("Manrope", 12))
        using (var ink = new SolidBrush(ColorTranslator.FromHtml("#201C18")))
        using (var olive = new SolidBrush(ColorTranslator.FromHtml("#665A44")))
        using (var line = new SolidBrush(ColorTranslator.FromHtml("#C2B299")))
        using (var edge = new Pen(ColorTranslator.FromHtml("#8C7A5B")))
        {
            Spaced(g, "WAR OF REALMS", title, ink, 34, 24 * .12f);
            string words = turkish ? "Kurulum a\u00e7\u0131l\u0131yor\u2026" : "Opening the setup\u2026";
            Spaced(g, words, text, olive, 76, 0);
            g.SmoothingMode = SmoothingMode.None;
            g.FillRectangle(line, 56, 114, Width - 112, 2);
            g.FillRectangle(ink, 56, 114, (Width - 112) * Math.Min(100, Done) / 100, 2);
            g.DrawRectangle(edge, 0, 0, Width - 1, Height - 1);
        }
    }

    // One line in the middle, with room between the letters.
    void Spaced(Graphics g, string text, Font font, Brush brush, float y, float gap)
    {
        using (var f = new StringFormat(StringFormat.GenericTypographic))
        {
            f.FormatFlags |= StringFormatFlags.MeasureTrailingSpaces;
            if (gap == 0)
            {
                g.DrawString(text, font, brush, (Width - g.MeasureString(text, font, 9999, f).Width) / 2, y, f);
                return;
            }
            float x = -gap;
            foreach (char c in text) x += g.MeasureString(c.ToString(), font, 9999, f).Width + gap;
            x = (Width - x) / 2;
            foreach (char c in text)
            {
                g.DrawString(c.ToString(), font, brush, x, y, f);
                x += g.MeasureString(c.ToString(), font, 9999, f).Width + gap;
            }
        }
    }
}
