"""按需求文字独立写的参考模型（不读取 ST 源码）。证据类型：REFERENCE_MODEL。
运行：python reference_model.py    逐行核对 reducer_cases.csv
"""
import csv, sys
from pathlib import Path


class Reducer:
    def __init__(self):
        self.high = True             # 上电时已经为高的信号不算上升沿
        self.clear('NoReason')

    def clear(self, reason):
        self.status, self.reason, self.ratio, self.valid, self.last_id = 'NoResult', reason, 0.0, False, 0
        self.count = {'Pass': 0, 'Fail': 0, 'Invalid': 0, 'Ignored': 0}

    def cycle(self, new, sid, ok, rpm_in, rpm_out, reset):
        rising, self.high = new and not self.high, new
        if reset:
            return self.clear('ResetDone')
        if not rising:
            return
        if sid <= self.last_id:
            self.reason = 'IdNotPositive' if sid <= 0 else 'IdRepeated' if sid == self.last_id else 'IdBackward'
            self.count['Ignored'] += 1
            return
        self.last_id = sid
        if ok and abs(rpm_out) >= 0.01:
            self.ratio, self.valid = abs(rpm_in / rpm_out), True
            inside = 99 <= self.ratio <= 101
            self.status, self.reason = ('Pass', 'InRange') if inside else ('Fail', 'OutOfRange')
        else:
            self.ratio, self.valid, self.status = 0.0, False, 'Invalid'
            self.reason = 'OutputTooSmall' if ok else 'FlagInvalid'
        self.count[self.status] += 1

    def outputs(self):
        return [self.status, self.reason, self.ratio, self.valid] + [self.count[k] for k in ('Pass', 'Fail', 'Invalid', 'Ignored')]


def check(path):
    box, bad, n = {}, [], 0
    with open(path, encoding='utf-8-sig', newline='') as f:
        for r in csv.DictReader(f):
            m = box.setdefault(r['instance'], Reducer())
            for _ in range(int(r['cycles'])):
                m.cycle(r['NewSample'] == '1', int(r['SampleId']), r['Valid'] == '1', float(r['InputRpm']), float(r['OutputRpm']), r['ResetStats'] == '1')
            want = [r['expStatus'], r['expReason'], float(r['expRatio']), r['expRatioValid'] == '1'] + [int(r[k]) for k in ('expPass', 'expFail', 'expInvalid', 'expIgnored')]
            n += 1
            if any(abs(a - b) > 1e-9 if isinstance(b, float) else a != b for a, b in zip(m.outputs(), want)):
                bad.append((r['case'], r['step'], want, m.outputs()))
    return n, bad


if __name__ == '__main__':
    n, bad = check(Path(__file__).with_name('reducer_cases.csv'))
    for b in bad:
        print('FAIL 用例 %s 第 %s 步  期望 %s  实际 %s' % b)
    print(f'REFERENCE_MODEL: {n} 步，{len(bad)} 处不符 ->', 'FAIL' if bad else 'PASS')
    sys.exit(bool(bad))
