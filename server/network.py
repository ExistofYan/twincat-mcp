import ipaddress, socket, os, subprocess
import common as c

def validate(s):
    ip=ipaddress.IPv4Address(s.strip())
    if not any(ip in ipaddress.ip_network(n) for n in ('10.0.0.0/8','172.16.0.0/12','192.168.0.0/16')):
        raise ValueError('只能使用内网 IPv4')
    return str(ip)
def select():
    cfg=c.settings()
    default=validate(cfg['suggested_client'])
    peer=validate(input(f'上网机 IPv4 [回车用 {default}] > ') or default)
    try:
        with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as s:
            s.connect((peer,8001))
            local=validate(s.getsockname()[0])
    except (OSError,ValueError):
        local=validate(cfg['preferred_server'])
    host=validate(input(f'离线机绑定 IPv4 [回车用 {local}] > ') or local)
    if host==peer: raise ValueError('双机 IP 不能相同，单机请用 start_local')
    with socket.socket() as probe: probe.bind((host,0))
    return host,peer,cfg['port']

def firewall():
    if os.name!='nt': raise ValueError('仅 Windows')
    host,peer,port=select()
    name=f'TwinCAT-Portable-{host}-{peer}-{port}'
    print(f'{peer} -> {host}:{port} TCP，仅域/专用网络。需管理员权限及单位授权。')
    action=input('输入 ADD 添加或 REMOVE 撤销，回车取消 > ').strip()
    if action not in ('ADD','REMOVE'): return
    cmd=[os.path.join(os.environ['SystemRoot'],'System32','netsh.exe'),'advfirewall','firewall']
    if action=='ADD':
        cmd+=['add','rule','name='+name,'dir=in','action=allow','protocol=TCP',f'localport={port}',
              'localip='+host,'remoteip='+peer,'profile=domain,private','program='+os.path.abspath(os.sys.executable)]
    else: cmd+=['delete','rule','name='+name,'dir=in']
    subprocess.run(cmd,check=True)
