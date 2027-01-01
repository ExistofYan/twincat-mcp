"""What this PC has for building TwinCAT C++. Read from the disk and from Visual Studio's own list; nothing is started except vswhere.exe.

Beckhoff (TC1300, "Installation"): Visual Studio 2017 to 2026 with "Desktop development with C++" and "MSBuild support for LLVM (clang-cl)
toolset". The XAE Shell alone can use finished C++ modules, but cannot create or build C++ projects."""
import json, os, subprocess
from pathlib import Path
import common as c

CPP, CLANG = 'Microsoft.VisualStudio.Component.VC.Tools.x86.x64', 'Microsoft.VisualStudio.Component.VC.Llvm.ClangToolset'
LOOK = None                  # tests put a function here
_known = None


def _studios(need):
    exe = Path(os.environ.get('ProgramFiles(x86)', '')) / 'Microsoft Visual Studio' / 'Installer' / 'vswhere.exe'
    if not exe.is_file():
        return []
    try:
        r = subprocess.run([str(exe), '-products', '*', '-requires', need, '-format', 'json', '-utf8'], capture_output=True, timeout=30, stdin=subprocess.DEVNULL, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        return [{'name': x.get('displayName'), 'version': x.get('installationVersion')} for x in json.loads(r.stdout.decode('utf-8', 'replace') or '[]') if 'BuildTools' not in str(x.get('productId'))]
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return []


def _wizards():
    from tools.system import tc_root
    root, out = tc_root(), {}
    base = root / 'Components' if root else None
    if base and base.is_dir():
        for p in base.rglob('*Wizard*.vsz'):
            out[p.stem.lower()] = str(p)
    return out


def look(refresh=False):
    """{ready: True/False/None, visual_studio, clang, wizards, xae, missing}. None: cannot be told here (not Windows)."""
    global _known
    if LOOK:
        return LOOK()
    if os.name != 'nt':
        return {'ready': None, 'missing': [], 'note': '只能在离线机的 Windows 上检查'}
    if _known is None or refresh:
        vs, clang, wiz = _studios(CPP), _studios(CLANG), _wizards()
        _known = {'visual_studio': vs, 'clang_toolset': bool(clang), 'wizards': wiz}
    d = dict(_known, wizards=sorted(_known['wizards']))
    ids = c.settings()['xae']['progids']
    d['xae_for_cpp'] = [p for p in ids if p.lower().startswith('visualstudio.dte')]
    miss = []
    if not d['visual_studio']:
        miss.append('没有装带“使用 C++ 的桌面开发”的 Visual Studio（2017 以上，专业版或企业版）')
    elif not d['clang_toolset']:
        miss.append('Visual Studio 缺单个组件“对 LLVM (clang-cl) 工具集的 MSBuild 支持”')
    if 'tcversioneddriverwizard' not in _known['wizards']:
        miss.append('没有找到 TwinCAT C++ 工程模板（4024 用完整安装包，4026 装 TC1300 工作负载）')
    if not d['xae_for_cpp']:
        miss.append('本服务现在用的是 TcXaeShell，倍福说明它不能新建或编译 C++ 工程；要在 settings.json 的 xae.progids 最前面加上带 TwinCAT 的 Visual Studio，例如 VisualStudio.DTE.17.0')
    return dict(d, missing=miss, ready=not miss, source='倍福 TC1300 安装要求')


def need():
    """Before anything is made: stop with the list of what is missing instead of a failed wizard."""
    d = look()
    if d.get('ready') is False:
        raise c.ToolError('CPP_NOT_READY', '这台电脑还不能新建或编译 TwinCAT C++ 工程：' + '；'.join(d['missing']), '补齐后再试；只是使用已经编译好的 C++ 模块（.tmc/.tmx）不需要这些，用 tc_module(action="add")', missing=d['missing'], cpp=d)
    return d


def tries(name):
    """Name of a wizard, then the full path of its file."""
    full = (_known or {}).get('wizards', {}).get(name.lower()) if not LOOK else None
    return [name] + ([full] if full else [])
