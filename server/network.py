import ipaddress, socket, os, subprocess
import common as c

def validate(s):
    ip=ipaddress.IPv4Address(s.strip())
    if not any(ip in ipaddress.ip_network(n) for n in ('10.0.0.0/8','172.16.0.0/12','192.168.0.0/16')):
        raise ValueError('只能使用内网 IPv4')
    return str(ip)
NETID_NOTE = 'AMS NetId 是 TwinCAT 的逻辑编号，不是 IP；前四段像 IP 也可能是以前的地址。电脑的 IP 只看 pc_ipv4'

def addresses():
    """IPv4 addresses of this PC, the one this service listens on first. Never derived from the AMS NetId."""
    try:
        found={x[4][0] for x in socket.getaddrinfo(socket.gethostname(),None,socket.AF_INET)}
    except OSError:
        found=set()
    first=[c.HOST_IP] if c.HOST_IP and c.HOST_IP!='127.0.0.1' else []
    return first+sorted(x for x in found if not x.startswith('127.') and x not in first)
def route_to(peer):
    """The private address of this PC on the way to peer, or None."""
    try:
        with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as s:
            s.connect((peer,8001))
            return validate(s.getsockname()[0])
    except (OSError,ValueError):
        return None
def select():
    cfg=c.settings()
    default=validate(cfg['suggested_client'])
    peer=validate(input(f'上网机 IPv4 [回车用 {default}] > ') or default)
    local=route_to(peer) or validate(cfg['preferred_server'])
    host=validate(input(f'离线机绑定 IPv4 [回车用 {local}] > ') or local)
    if host==peer: raise ValueError('双机 IP 不能相同，单机请用 start_local')
    with socket.socket() as probe: probe.bind((host,0))
    return host,peer,cfg['port']

def firewall():
    if os.name!='nt': raise ValueError('仅 Windows')
    host,peer,port=select()
    n=input('给第几个服务放行？第一个直接回车，第二个输入 2 > ').strip() or '1'
    if n not in ('1','2','3','4'): raise ValueError('服务编号只能是 1-4')
    port+=int(n)-1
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
