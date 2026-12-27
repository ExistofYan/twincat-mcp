"""The question bank as a test: TCMCP_SELFTEST=check_bank python server/main.py selftest, with TCMCP_BANK=C05,H for some of them."""
import json, os
from check_v3 import Kit
import bank


def run(t, s):
    only = [x.strip() for x in os.environ.get('TCMCP_BANK', '').split(',') if x.strip()]
    rows = bank.run(Kit(t, s), only)
    if os.environ.get('TCMCP_BANK_OUT'):
        with open(os.environ['TCMCP_BANK_OUT'], 'w', encoding='utf-8') as f:
            json.dump(rows, f, ensure_ascii=False, indent=1)
    n = {k: sum(r['status'] == k for r in rows) for k in dict.fromkeys(r['status'] for r in rows)}
    print('  ' + '，'.join(f'{k} {v}' for k, v in n.items()) + f'，共 {len(rows)} 题')
    t.check(not n.get('失败'), 'question bank: no question failed')
