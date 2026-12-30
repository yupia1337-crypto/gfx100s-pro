using System;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Windows.Forms;
[assembly: AssemblyTitle("GFX Camera Studio")]
[assembly: AssemblyProduct("GFX Camera Studio")]
[assembly: AssemblyDescription("GFX100S · Camera Studio")]
[assembly: AssemblyVersion("0.23.1.0")]
[assembly: AssemblyFileVersion("0.23.1.0")]
[assembly: AssemblyInformationalVersion("0.23.01")]

internal static class CameraStudio
{
    private static string FindStudio()
    {
        var folder = new DirectoryInfo(AppDomain.CurrentDomain.BaseDirectory);
        for(int i = 0; folder != null && i < 5; i++, folder = folder.Parent)
        {
            string lib = Path.Combine(folder.FullName, @"studio\manager23");
            if(File.Exists(Path.Combine(lib,"main.py")) && File.Exists(Path.Combine(lib,"candidate.txt")))
                return lib;
        }
        throw new DirectoryNotFoundException("未找到工程目录中的 studio\\manager23。请将程序放回 GFX100S 工程。");
    }

    [STAThread]
    public static int Main(string[] args)
    {
        bool check = args.Length == 1 && args[0] == "--self-check";
        try
        {
            string root = FindStudio();
            string runtime = Path.Combine(root,"runtime-0.23.01");
            string name = check ? "python.exe" : "pythonw.exe";
            string exe = Path.Combine(runtime, name);
            if (!File.Exists(exe))
                exe = Path.GetFullPath(Path.Combine(root, @"..\.venv\Scripts\" + name));
            if (!File.Exists(exe))
                throw new FileNotFoundException("找不到运行环境。可在工程目录运行 studio\\manager23\\重建运行环境.cmd。");
            string options = "-B -X utf8 " + (check ? "selfcheck.py" : "main.py");
            if (!check && args.Length>0 && File.Exists(args[0]))
                options += " \"" + Path.GetFullPath(args[0]) + "\"";
            var start = new ProcessStartInfo(exe, options);
            start.WorkingDirectory = root;
            start.CreateNoWindow = true;
            start.UseShellExecute = false;
            start.EnvironmentVariables.Remove("PYTHONHOME");
            start.EnvironmentVariables.Remove("PYTHONPATH");
            start.EnvironmentVariables.Remove("QT_PLUGIN_PATH");
            start.EnvironmentVariables.Remove("QT_QPA_PLATFORM_PLUGIN_PATH");
            if (check)
                start.EnvironmentVariables["QT_QPA_PLATFORM"]="offscreen";
            else
                start.EnvironmentVariables["QT_QPA_PLATFORM"]="windows";
            using(var p = Process.Start(start))
            {
                p.WaitForExit();
                if (p.ExitCode != 0 && !check)
                    MessageBox.Show("启动或运行异常。请查看本机资料库中的 studio.log，或运行 GFX Camera Studio.cmd 查看错误信息。", "GFX Camera Studio");
                return p.ExitCode;
            }
        }
        catch(Exception error)
        {
            if(!check) MessageBox.Show(error.Message, "GFX Camera Studio");
            return 1;
        }
    }
}
