"""Synthetic device descriptions, topologies and axis links. No real product."""


def _ent(i, s, b, n, t):
    return f'<Entry><Index>#x{i:04x}</Index><SubIndex>{s}</SubIndex><BitLen>{b}</BitLen><Name>{n}</Name><DataType>{t}</DataType></Entry>'


def esi(rev='#x00010000', channels=1, velocity=True, product='#x00001234', name='SV-1', swap=False):
    """CiA402 drive. velocity=False leaves out the target velocity, so that the entries behind it move."""
    pdos = ''
    for ch in range(channels):
        o = ch * 0x800
        pdos += (f'<RxPdo Fixed="1" Sm="2"><Index>#x{0x1600 + ch * 16:04x}</Index><Name>Ch{ch + 1} Outputs</Name>' + _ent(0x6040 + o, 0, 16, 'Controlword', 'UINT') + _ent(0x607A + o, 0, 32, 'Target position', 'DINT')
                 + (_ent(0x60FF + o, 0, 32, 'Target velocity', 'DINT') if velocity else '') + _ent(0x6071 + o, 0, 16, 'Target torque', 'INT') + _ent(0x6060 + o, 0, 8, 'Modes of operation', 'SINT') + '<Entry><Index>0</Index><BitLen>8</BitLen></Entry></RxPdo>'
                 f'<TxPdo Fixed="1" Sm="3"><Index>#x{0x1A00 + ch * 16:04x}</Index><Name>Ch{ch + 1} Inputs</Name>' + _ent(0x6041 + o, 0, 16, 'Statusword', 'UINT') + _ent(0x6064 + o, 0, 32, 'Position actual value', 'DINT')
                 + _ent(0x606C + o, 0, 32, 'Velocity actual value', 'DINT') + _ent(0x6077 + o, 0, 16, 'Torque actual value', 'INT') + _ent(0x6061 + o, 0, 8, 'Modes of operation display', 'SINT') + '</TxPdo>')
    return ('<EtherCATInfo><Vendor><Id>#x00000999</Id><Name>Demo Drives</Name></Vendor><Descriptions><Devices><Device Physics="YY">'
            f'<Type ProductCode="{product}" RevisionNo="{rev}">{name}</Type><Name LcId="1033">Servo {name}</Name>'
            '<Sm StartAddress="#x1000" ControlByte="#x26" Enable="1">MBoxOut</Sm><Sm StartAddress="#x1080" ControlByte="#x22" Enable="1">MBoxIn</Sm><Sm StartAddress="#x1100" ControlByte="#x64" Enable="1">Outputs</Sm><Sm StartAddress="#x1400" ControlByte="#x20" Enable="1">Inputs</Sm>'
            + pdos + '<Mailbox><CoE SdoInfo="1" PdoAssign="1" PdoConfig="1"/></Mailbox><Dc><OpMode><Name>DC</Name><Desc>DC-Synchron</Desc><AssignActivate>#x0300</AssignActivate></OpMode></Dc></Device></Devices></Descriptions></EtherCATInfo>')


def sdo(index, sub, value, size=4, note=''):
    """One CoE start-up entry as a .tsproj stores it."""
    t = note.encode() + b'\0'
    return (b'\0\0\3\0' + (8 + size).to_bytes(4, 'little') + len(t).to_bytes(4, 'little') + bytes(20) + bytes([0x20]) + index.to_bytes(2, 'little') + bytes([sub]) + bytes(4) + value.to_bytes(size, 'little') + t).hex()


def drives(n=2, rev='#x00010000', startup=''):
    """An EtherCAT master with n drives, each with the CiA402 PDOs of esi()."""
    e = lambda i, name, t, l: f'<Entry Name="{name}" Index="#x{i:04x}"><Type>{t}</Type></Entry>'
    box = lambda i: (f'<Box Id="{i}" BoxType="9099"><Name>Drive {i}</Name><EtherCAT VendorId="#x00000999" ProductCode="#x00001234" RevisionNo="{rev}" Type="SV-1">'
                     '<Pdo Name="Ch1 Outputs" Index="#x1600" SyncMan="2" InOut="1">' + e(0x6040, 'Controlword', 'UINT', 16) + e(0x607A, 'Target position', 'DINT', 32) + e(0x60FF, 'Target velocity', 'DINT', 32) + e(0x6071, 'Target torque', 'INT', 16) + e(0x6060, 'Modes of operation', 'SINT', 8) + '</Pdo>'
                     '<Pdo Name="Ch1 Inputs" Index="#x1a00" SyncMan="3">' + e(0x6041, 'Statusword', 'UINT', 16) + e(0x6064, 'Position actual value', 'DINT', 32) + e(0x606C, 'Velocity actual value', 'DINT', 32) + e(0x6077, 'Torque actual value', 'INT', 16) + e(0x6061, 'Modes of operation display', 'SINT', 8) + '</Pdo>'
                     + (f'<MBoxUserCmdData>{startup}</MBoxUserCmdData>' if startup and i == 1 else '') + '</EtherCAT></Box>')
    return '<Device Id="1" DevType="111"><Name>Master</Name>' + ''.join(box(i) for i in range(1, n + 1)) + '</Device>'


def mappings(rows):
    """[(owner a, variable a, owner b, variable b)] as the Mappings part of a .tsproj."""
    return '<Mappings>' + ''.join(f'<OwnerA Name="{a}"><OwnerB Name="{b}"><Link VarA="{va}" VarB="{vb}"/></OwnerB></OwnerA>' for a, va, b, vb in rows) + '</Mappings>'


def axis_links(i, drive=None, enc=None, plc=('ToPlc', 'FromPlc')):
    """Links of NC axis i to the PLC and to a drive."""
    a, p = f'TINC^NC-Task 1 SAF^Axes^Axis {i}', 'TIPC^PLC1^PLC1 Instance'
    out = [r for r in ((a, 'Outputs^ToPlc', p, f'PlcTask Inputs^GVL_Axis.stAxis{i}.NcToPlc'), (a, 'Inputs^FromPlc', p, f'PlcTask Outputs^GVL_Axis.stAxis{i}.PlcToNc')) if r[1].split('^')[1] in plc]
    if drive:
        out += [(a, 'Drive^Outputs^Out^nOutData1', f'TIID^Master^Drive {drive}', 'Ch1 Outputs^Target position'), (a, 'Drive^Outputs^Out^nCtrl1', f'TIID^Master^Drive {drive}', 'Ch1 Outputs^Controlword')]
    if enc or drive:
        out += [(a, 'Enc^Inputs^In^nDataIn1', f'TIID^Master^Drive {enc or drive}', 'Ch1 Inputs^Position actual value')]
    return out
