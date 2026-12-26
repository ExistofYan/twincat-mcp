"""Parsed PLC objects kept between calls, keyed by path and content hash.

The file is read every time, so an outside edit is always seen; only the XML and header parsing
is saved. Callers get their own top-level dict; nested parts are shared and must not be changed.
"""
import collections, threading
from lib import tcobj

MAX = 4000
_lock = threading.Lock()
_data = collections.OrderedDict()
stats = {'hit': 0, 'miss': 0}


def parse(rel, text, digest):
    with _lock:
        row = _data.get(rel)
        if row and row[0] == digest:
            _data.move_to_end(rel)
            stats['hit'] += 1
            return dict(row[1])
    obj = tcobj.parse(text)
    with _lock:
        stats['miss'] += 1
        _data[rel] = (digest, obj)
        while len(_data) > MAX:
            _data.popitem(last=False)
    return dict(obj)
