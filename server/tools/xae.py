import os, ctypes, subprocess, threading, time
import common as c
from tools.environment import shell

gate=threading.Lock()
last=-100.0
@c.tool('twincat_open_software','仅打开 TwinCAT XAE Shell 窗口（不加载项目、不激活 PLC）。settings.json 中 xae.confirm_start 为 true 时需在离线机确认。',group='xae',readonly=False)
def launch():
    global last
    if c.LEVEL>=2:
        # Same single, reusable XAE as the automation tools: never a second, unmanaged window.
        from tools import automation
        st=automation.ensure_started(explicit=True)
        return {'launched':not st.get('reused'),'reused':bool(st.get('reused')),'automation':True}
    if any(type(v) is int and v>0 for v in running().values()):
        return {'launched':False,'already_running':True,'note':'XAE 已在运行，没有再打开一个'}
    exe=shell()
    if not exe: raise ValueError('没有在标准目录检测到 TwinCAT XAE Shell，请检查安装路径')
    if not gate.acquire(False): raise ValueError('已有打开请求等待确认')
    try:
        if time.monotonic()-last < 10: raise ValueError('操作过于频繁，请稍后再试')
        last=time.monotonic()
        if c.settings()['xae']['confirm_start']:
            user=ctypes.WinDLL('user32',use_last_error=True)
            msg=user.MessageBoxW
            msg.argtypes=[ctypes.c_void_p,ctypes.c_wchar_p,ctypes.c_wchar_p,ctypes.c_uint]
            msg.restype=ctypes.c_int
            source='局域网客户端' if c.LAN else '本机客户端'
            if msg(None,source+'请求启动 TwinCAT XAE。仅打开软件。是否允许？\n'+str(exe),
                   'TwinCAT MCP | 确认启动',0x4|0x100|0x20|0x10000)!=6:
                return {'launched':False,'reason':'本机未允许启动'}
        proc=subprocess.Popen([str(exe)],cwd=exe.parent,stdin=subprocess.DEVNULL,
                              stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        return {'launched':True,'pid':proc.pid,'ui_verified':False}
    finally: gate.release()

@c.tool('twincat_running','检查本机 XAE Shell 进程，只报告进程数量，不返回窗口标题。',group='xae')
def running():
    if os.name!='nt': return {'available':False}
    import csv
    prog=os.path.join(os.environ['SystemRoot'],'System32','tasklist.exe')
    out=subprocess.run([prog,'/FO','CSV','/NH'],capture_output=True,timeout=8,check=True)
    names=[r[0].lower() for r in csv.reader(out.stdout.decode('utf-8','replace').splitlines()) if r]
    return {k:names.count(k.lower()) for k in ('TcXaeShell.exe','TcXaeShell64.exe')}
