"""Long work with a receipt. A request key names one piece of work: sending it again returns the
same job, it never runs twice. Jobs run one after another. Receipts survive a service restart; a job
that was running at that moment is reported as unknown and is not repeated.
"""
import collections, hashlib, json, os, queue, threading, time, uuid
import common as c
from lib import diag

KEEP = 200
_cv = threading.Condition()
_jobs = collections.OrderedDict()       # handle -> job
_queue = queue.Queue()
_thread = None
_loaded_from = None


def _file():
    d = c.output_dir() / 'state'
    d.mkdir(exist_ok=True)
    return d / 'jobs.json'


def _save():
    f = _file()
    tmp = f.with_suffix('.tmp')
    tmp.write_text(json.dumps(list(_jobs.values()), ensure_ascii=False, default=str), encoding='utf-8')
    os.replace(tmp, f)


def _load():
    global _loaded_from
    f = _file()
    if _loaded_from == f:
        return
    _loaded_from = f
    _jobs.clear()
    try:
        rows = json.loads(f.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        rows = []
    for j in rows:
        if j['state'] in ('queued', 'running'):
            j['note'] = '服务在任务运行时中断，结果未知，没有自动重做' if j['state'] == 'running' else '服务中断前尚未开始，没有执行'
            j['state'] = 'unknown' if j['state'] == 'running' else 'cancelled'
        _jobs[j['handle']] = j


def submit(tool, args, key, runner, retry=False):
    global _thread
    digest = hashlib.sha256(json.dumps([tool, args], sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    with _cv:
        _load()
        old = next((j for j in _jobs.values() if j['key'] == key), None)
        if old:
            if old['digest'] != digest:
                raise c.ToolError('REQUEST_KEY_CONFLICT', '这个 request_key 已用于另一个请求', '不同的工作用新的 request_key', job=old['handle'])
            if not (retry and old['state'] in ('failed', 'cancelled')):
                return dict(old, existing=True)
            old['key'] = key + '#' + old['handle']           # the finished attempt keeps its result under its own handle
        job = {'handle': uuid.uuid4().hex[:12], 'key': key, 'tool': tool, 'digest': digest, 'state': 'queued',
               'submitted': time.strftime('%Y-%m-%d %H:%M:%S'), 'seconds': None, 'failed': None, 'result': None}
        _jobs[job['handle']] = job
        while len(_jobs) > KEEP:
            oldest = next(iter(_jobs.values()))
            if oldest['state'] in ('queued', 'running'):
                break
            _jobs.popitem(last=False)
        _save()
        _queue.put((job, args, runner))
        if _thread is None or not _thread.is_alive():
            _thread = threading.Thread(target=_run, name='jobs', daemon=True)
            _thread.start()
    return dict(job, existing=False)


def _run():
    while True:
        job, args, runner = _queue.get()
        with _cv:
            if job['state'] != 'queued':
                continue
            job['state'] = 'running'
            _save()
        t0 = time.monotonic()
        job['_t0'] = t0
        me = threading.get_ident()
        c.CANCEL.pop(me, None)
        job['_thread'] = me
        try:
            data, failed = runner(job['tool'], args)
        except Exception as e:
            data, failed = {'ok': False, 'code': 'INTERNAL', 'error': type(e).__name__}, True
        with _cv:
            job.pop('_t0', None)
            job.pop('_thread', None)
            c.CANCEL.pop(me, None)
            stopped = isinstance(data, dict) and data.get('code') == 'CANCELLED'
            unknown = isinstance(data, dict) and data.get('outcome_unknown')
            job.update(state='cancelled' if stopped else 'unknown' if unknown else ('failed' if failed else 'done'), failed=failed, result=data,
                       seconds=round(time.monotonic() - t0, 1))
            _save()
            _cv.notify_all()


CLASS = (                                 # what a failure means for the next step
    ('需要人处理', False, '停止，告诉用户要做什么；不要换别的办法绕开', ('NOT_CONFIRMED', 'XAE_DIALOG', 'NOT_CONFIG', 'OFFLINE_MODE', 'LEVEL_TOO_LOW', 'NOT_ALLOWED', 'WRITE_NOT_ALLOWED', 'TARGET_NOT_ALLOWED', 'SAFETY_READ_ONLY', 'READ_ONLY', 'PATH_NOT_ALLOWED', 'CUSTOM_BUILD_EVENT',
                                                                 'XAE_CLOSED', 'XAE_UNSAVED', 'XAE_AMBIGUOUS', 'XAE_OTHER_PROJECT', 'XAE_UNREACHABLE', 'XAE_NOT_FOUND', 'NOT_INSTALLED', 'CONFIRM_TIMEOUT', 'TOOL_LOCKED')),
    ('XAE 自身故障', False, '不要重试，也不要改工程文件：告诉用户 XAE 在崩溃，给出 crashes 里的特征，按 docs/XAE崩溃处理.md 处理', ('XAE_CRASHED',)),
    ('暂时忙', True, '等几秒后用同一个 request_key 加 retry=true 再做一次；连续两次仍忙就停止', ('XAE_BUSY', 'CONFIRM_BUSY', 'FILE_LOCKED', 'XAE_NOT_STARTED', 'XAE_NOT_RUNNING')),
    ('程序要修正', False, '按错误明细修改后，用新的 request_key 提交', ('BUILD_FAILED', 'BUILD_REQUIRED', 'TEST_FAILED', 'CHECK_FAILED', 'PROJECT_LOAD_FAILED', 'PROJECT_FILE_BROKEN')),
    ('结果未知', False, '先读回实际状态，再决定要不要重做', ('TIMEOUT', 'XAE_DIED', 'BUILD_UNPROVEN', 'UNCERTAIN', 'NOT_APPLIED', 'INTERNAL')),
)


def outcome(job):
    """How the next step should treat a finished job: {category, retryable, next}."""
    if job['state'] in ('queued', 'running'):
        return None
    if job['state'] == 'done':
        return {'category': '完成', 'retryable': False, 'next': '取结果；不要重做'}
    if job['state'] == 'unknown' and (job.get('result') or {}).get('code') != 'XAE_DIALOG':
        return {'category': '结果未知', 'retryable': False, 'next': next(x[2] for x in CLASS if x[0] == '结果未知')}
    if job['state'] == 'cancelled':
        return {'category': '已取消', 'retryable': True, 'next': '需要时用同一个 request_key 加 retry=true'}
    code = job['result'].get('code') if isinstance(job.get('result'), dict) else None
    for name, again, todo, codes in CLASS:
        if code in codes:
            return {'category': name, 'code': code, 'retryable': again, 'next': todo}
    return {'category': '请求要修正', 'code': code, 'retryable': False, 'next': '按 error 和 hint 改参数后，用新的 request_key 提交'}


def view(handle, result=False, wait_s=0):
    end = time.monotonic() + wait_s
    with _cv:
        _load()
        job = _jobs.get(handle)
        if not job:
            raise c.ToolError('OBJECT_NOT_FOUND', '没有这个任务：' + handle, '用 job(action="list") 查看')
        while job['state'] in ('queued', 'running') and (left := end - time.monotonic()) > 0:
            _cv.wait(left)
        out = {k: v for k, v in job.items() if k not in ('digest', '_t0', '_thread', 'result')}
        if job.get('_t0'):
            out['seconds'] = round(time.monotonic() - job['_t0'], 1)
            out['progress'] = next((a for a in diag.active() if a['tool'] == job['tool']), None)
        # A running job stops at its next step, or as soon as it only waits for XAE. What XAE is doing is not cut.
        out['cancellable'] = job['state'] in ('queued', 'running')
        if job.get('stop_requested') and job['state'] == 'running':
            out['stopping'] = True
        if end_state := outcome(job):
            out['outcome'] = end_state
        if result:
            out['result'] = job['result']
        return out


def cancel(handle):
    with _cv:
        _load()
        job = _jobs.get(handle)
        if job and job['state'] == 'queued':
            job['state'] = 'cancelled'
            _save()
        elif job and job['state'] == 'running' and job.get('_thread'):
            job['stop_requested'] = True
            c.CANCEL[job['_thread']] = True
            _cv.wait(3)
    return view(handle)


def listing(limit=20):
    with _cv:
        _load()
        handles = list(_jobs)[-limit:]
    return [view(h) for h in reversed(handles)]


def reset():
    global _loaded_from
    with _cv:
        _jobs.clear()
        _loaded_from = None
