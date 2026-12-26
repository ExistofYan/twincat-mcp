using System;
using System.IO;
using System.Diagnostics;
class Launcher {
    static int Main(string[] args) {
        string mode = args.Length == 0 ? "local" : args[0];
        if (Array.IndexOf(new[]{"local","lan","selftest","diagnose","review","onsite","firewall","original"},mode)<0) return 2;
        string root = AppDomain.CurrentDomain.BaseDirectory;
        ProcessStartInfo info = new ProcessStartInfo(Path.Combine(root,"runtime","python.exe"),"-I -B -S -X utf8 server\\main.py "+mode);
        info.WorkingDirectory=root;
        info.UseShellExecute=false;
        using (Process child=Process.Start(info)) {
            child.WaitForExit();
            return child.ExitCode;
        }
    }
}
