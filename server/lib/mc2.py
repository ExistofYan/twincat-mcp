"""Tc2_MC2 for the offline checker: declarations of the motion blocks with a simplified axis behind them.

The declarations follow the Beckhoff manual (TF5000, PLC library Tc2_MC2). The code is not Beckhoff's: it is a
small model of an NC axis, good enough to run the logic of a program in st_test. What the model does not cover
ends with ErrorID 16#EEEE, so that a test can never pass on something that was not simulated.
"""
import functools
import re
from pathlib import Path

LIB = 'TC2_MC2'
NOT_SIMULATED = 0xEEEE
DATA = Path(__file__).resolve().parent.parent / 'data'
# Members of these are checked completely; the other types differ between library versions.
OPEN_TYPES = {'PLCTASKSYSTEMINFO', 'TWINCAT_SYSTEMINFOVARLIST', 'AXIS_REF', 'MC_AXISPARAMETER', 'ST_AXISSTATUS', 'ST_AXISPARAMETERSET', 'ST_DRIVEADDRESS', 'TRIGGER_REF', 'NCTOPLC_AXIS_REF', 'PLCTONC_AXIS_REF'}


# Members that differ between versions of the library. A compiler of 2026-12 with Tc2_MC2 3.3.75.0 refused them although the manual shows them.
DOUBTFUL = (
    (r'(?i)\bOpModeDWord\s*\.\s*[A-Za-z_]\w*', 'error', 'NcToPlc.OpModeDWord 是 DWORD，不是结构，不能写成员名（编译器：is no structured variable）'),
    (r'(?i)\bfEncScaleFactor(?:Numerator|Denominator)?\b', 'warning', 'ST_AxisParameterSet 的 fEncScaleFactor… 因库版本而异，Tc2_MC2 3.3.75.0 中没有；先用 plc_library_types 核对'),
)


def load(file, library):
    """{(OBJ, MEMBER): Unit}, the same key as stsim.Project.units."""
    from lib import stsim
    out = {}
    for m in re.finditer(r'^//== (\w+) ([\w.]+)\n(.*?)\n//--\n(.*?)(?=^//== |\Z)', (DATA / file).read_text(encoding='utf-8'), re.S | re.M):
        kind, (obj, _, member) = m[1], m[2].partition('.')
        tag = kind if kind in ('METHOD', 'ACTION', 'DUT', 'GVL') else 'POU'
        u = stsim.Unit(library, obj, member, m[3], m[4].strip(), 'NONE' if tag in ('DUT', 'GVL') else 'ST', tag)
        u.library = library
        out[(obj.upper(), member.upper())] = u
    return out


@functools.lru_cache(maxsize=1)
def units():
    return load('mc2.st', 'Tc2_MC2')


CAM = 'TC2_MC2_CAMMING'


@functools.lru_cache(maxsize=1)
def cams():
    """The cam blocks of Tc2_MC2_Camming (TF5050): tables, coupling, change of table."""
    return load('cam.st', 'Tc2_MC2_Camming')


@functools.lru_cache(maxsize=4)
def known(motion, cam=False):
    """What every project sees: the task information of TwinCAT and, with the libraries, the motion and cam blocks."""
    return {**load('system.st', 'TwinCAT'), **(units() if motion else {}), **(cams() if cam else {})}


def is_open(name):
    n = name.upper()
    return n in OPEN_TYPES or n.startswith(('NCTOPLC_', 'PLCTONC_'))


def blocks():
    """Function blocks and functions a program can call, in the order of the data file."""
    return [u for (o, m), u in {**units(), **cams()}.items() if not m and o.startswith('MC_') and u.header.get('kind') in ('FUNCTION_BLOCK', 'FUNCTION')]


def pins(u, scope):
    return [v for v in u.vars if v['scope'] == scope]


def simulated(u):
    return not re.search(r'Done := TRUE;\s*Error := TRUE; ErrorID := 16#EEEE;', u.impl_text)
