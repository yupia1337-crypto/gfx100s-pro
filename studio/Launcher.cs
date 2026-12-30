using System;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Windows.Forms;
[assembly: AssemblyTitle("GFX Color Studio")]
[assembly: AssemblyProduct("GFX Color Studio")]
[assembly: AssemblyVersion("1.4.1.0")]
[assembly: AssemblyInformationalVersion("1.04.01")]
class Launcher {
    [STAThread]
    static int Main(string[] args) {
        string home = Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "studio");
        if (!File.Exists(Path.Combine(home, "studio.py")))
            home = Path.GetFullPath(Path.Combine(AppDomain.CurrentDomain.BaseDirectory, @"..\..\studio"));
        bool check = args.Length == 1 && args[0] == "--layout-check";
        string python = Path.Combine(home, @".venv\Scripts\pythonw.exe");
        try {
            var info = new ProcessStartInfo(python, "-B -X utf8 studio.py" + (check ? " --layout-check" : ""));
            info.WorkingDirectory = home;
            info.UseShellExecute = false;
            if (check) info.EnvironmentVariables["QT_QPA_PLATFORM"] = "offscreen";
            using (Process p = Process.Start(info)) {
                p.WaitForExit();
                if (p.ExitCode != 0 && !check)
                    MessageBox.Show("启动失败。双击 GFX Color Studio.cmd 可查看错误信息。", "GFX Color Studio");
                return p.ExitCode;
            }
        } catch (Exception error) {
            if (!check) MessageBox.Show("请保留工程目录并检查 studio\\.venv。\n" + error.Message, "GFX Color Studio");
            return 1;
        }
    }
}
