"""演示的数据来源：生成一个 6 轴 CiA402 伺服工程，跑它自带的测试，再用离线模拟器逐周期运行，把每一帧写进 data.json。

python examples/servo_demo/record.py      不需要 TwinCAT，不连接设备
"""
import importlib, json, shutil, sys, time
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / 'server'))
import common as c, main
for f in (HERE.parents[1] / 'server/tools').glob('*.py'):
    if f.stem != '__init__':
        importlib.import_module('tools.' + f.stem)
from tools import servo, repair, visu as pages
from lib import visu, stsim, autofix, fs

NAMES=['J1 底座','J2 大臂','J3 小臂','J4 前臂','J5 手腕','J6 法兰']
axes=[{'name':n} for n in NAMES]
root=fs.AREAS['workspace']/'DemoArm'
if root.exists(): shutil.rmtree(root)
call=lambda n,**a: c.TOOLS[n][1](**a) if callable(c.TOOLS[n][1]) else c.TOOLS[n][2](**a)
call('project_checkout', project='projects/DemoMachine/DemoMachine.sln', name='DemoArm')
pp=next(fs.rel_of(p) for p in root.rglob('*.plcproj'))
t0=time.time(); out=servo.write(pp,axes); tw=time.time()-t0
chk=pages.visu_check(pp); t0=time.time(); tst=repair.run_tests(pp,out['tests']); tt=time.time()-t0
print(json.dumps({'out':{k:(len(v) if isinstance(v,list) else v) for k,v in out.items()},'write_s':round(tw,2),'check':chk['check'],'tests':tst['summary'],'tests_s':round(tt,1),'n_el':chk['elements']},ensure_ascii=False))

EN = {
    "六根轴使能": "Six axes enabled: the CiA402 state machine steps to Operation enabled",
    "CSP：": "CSP: six axes positioned together",
    "J6 切换": "J6 switches to CSV and turns at 240 °/s while the others keep positioning",
    "J5 驱动器": "J5 drive reports a fault: the PLC removes the enable of this axis",
    "复位后": "After the reset nothing starts by itself; enable again and return to zero"
}
model=autofix.load(pp)[0]; assert not model.compile()
sim=stsim.Sim(model); sim.home='PRG_ServoAxes'
S=lambda k,v: repair._set(sim,None,k,v); G=lambda k: repair._get(sim,None,k)
for i in range(1,7):
    p=f'GVL_Drive.stPar{i}.'
    for k,v in dict(fCountsPerUnit=364.088888888889,fVelocity=90.0,fAcc=180.0,fDec=180.0,fMaxVelo=1000.0,fTargetVelo=240.0,fTorqueVeloLimit=400.0,fSoftMin=-7200.0,fSoftMax=7200.0).items(): S(p+k,v)
S('GVL_Drive.fCycleMs',1.0)
ev=[]; cap=[]
def at(t,f): ev.append((int(t*1000),f))
def say(t,s): at(t,lambda:cap.append(s))
cmd=lambda i,k,v: S(f'GVL_Drive.stCmd{i}.{k}',v)
def pulse(t,i,k): at(t,lambda:cmd(i,k,True)); at(t+.06,lambda:cmd(i,k,False))
def move(t,pose,T):
    for i,a in enumerate(pose,1):
        if a is None: continue
        at(t,lambda i=i,a=a:(S(f'GVL_Drive.stPar{i}.fPosition',float(a)),S(f'GVL_Drive.stPar{i}.fVelocity',max(8.0,abs(a-G(f'GVL_Drive.stState{i}.fActPos'))/T))))
        pulse(t+.01,i,'bMoveAbs')
say(0,'六根轴使能，CiA402 状态机逐步进入 Operation enabled')
for i in range(1,7): at(.3+.12*i,lambda i=i:cmd(i,'bEnable',True))
say(1.5,'CSP：六轴同时定位'); move(1.5,[50,35,-60,0,-45,90],1.2)
move(3.7,[-45,58,-82,40,50,0],1.5)
say(5.9,'J6 切换到 CSV，按 240 °/s 连续旋转，其余轴继续定位')
pulse(5.6,6,'bModeCsv'); at(5.9,lambda:cmd(6,'bRunVelo',True)); move(6.0,[20,20,-35,-30,-70,None],1.5)
say(8.1,'J5 驱动器报故障：PLC 切断这根轴的使能'); 
at(8.1,lambda:S('GVL_Drive.stSetup5.bSimFault',True)); at(8.16,lambda:S('GVL_Drive.stSetup5.bSimFault',False))
at(8.5,lambda:cmd(6,'bRunVelo',False))
say(9.7,'复位后不会自己启动，重新使能再回零位')
at(9.7,lambda:S('GVL_Drive.bResetAll',True)); at(9.8,lambda:S('GVL_Drive.bResetAll',False))
at(10.2,lambda:cmd(5,'bEnable',True)); pulse(9.9,6,'bModeCsp'); move(10.9,[0,0,0,0,0,360*3],1.3)
END=13000
ev.sort(key=lambda x:x[0])
x=pages.Ctx(pp); pg=x.page('Visu_ServoMain')
class P:
    def __init__(s,e): s.e=e; s.rect,s.type,s.id=e.rect,e.type,e.id; s.x={n:v for n,v,_ in e.expressions()}
    def __getattr__(s,k): return getattr(s.e,k)
    def get(s,k,d=None):
        v=s.e.get(k,d) if d is not None else s.e.get(k)
        if k==visu.TEXT and v and s.x.get('text_variable'):
            return v.replace('{','') % G(s.x['text_variable'])
        if k==2477733581: return ''
        if k==4062784938 and s.type=='Lamp': return v if G(s.x['variable']) else 'X-Off'
        if k==2341735680 and s.x.get('color_variable') and G(s.x['color_variable']): return 0xFF7FC97F
        if k in visu.VALUE_MEMBER.values() and s.type=='Lamp': return ''
        return v
visu.LAMP['Off']='#D5DAE0'
els=[P(e) for e in pg.elements]
FPS=12; frames=[]; rows=[]; step=1000/FPS; nextf=0; t0=time.time(); ei=0
for ms in range(END+1):
    while ei<len(ev) and ev[ei][0]<=ms: ev[ei][1](); ei+=1
    if ms%10==0: rows.append([ms]+[round(G(f'GVL_Drive.stState{i}.{k}'),4) for i in range(1,7) for k in ('fSetPos','fActPos','fPosDiff','fActVelo')])
    if ms>=nextf:
        frames.append({'t':ms,'cap':cap[-1],'en':next(v for k,v in EN.items() if cap[-1].startswith(k)),'q':[G(f'GVL_Drive.stState{i}.fActPos') for i in range(1,7)],'trip':[G(f'GVL_Drive.stState{i}.bTrip') for i in range(1,7)],'on':[G(f'GVL_Drive.stState{i}.bOperational') for i in range(1,7)],
          'svg':''.join(visu._svg_el(e,None,1) for e in els if e.rect[1]<345)}); nextf+=step
    sim.scan(['PRG_ServoAxes'],1)
print(len(frames),round(time.time()-t0,1)); json.dump({'frames':frames,'rows':rows},open(HERE / 'data.json', 'w', encoding='utf-8'),ensure_ascii=False)
