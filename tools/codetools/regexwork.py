"""One pattern on one text, for plugins/dev.py: run in a process of its own, which can be stopped when a pattern never ends."""
import json
import re
import sys

job = json.loads(sys.stdin.buffer.read().decode('utf-8'))
rx = re.compile(job['pattern'], job['flags'])
text = job['text']
names = {v: k for k, v in rx.groupindex.items()}
rows = [['位置', '匹配'] + [names.get(i, f'第 {i} 组') for i in range(1, rx.groups + 1)]]
marked, last = [], 0
for m in rx.finditer(text):
    rows.append([f'{m.start()}–{m.end()}', m.group(0)[:50], *[(g or '')[:40] for g in m.groups()]])
    marked.append(text[last:m.start()] + '【' + m.group(0) + '】')
    last = m.end()
    if len(rows) > 500:
        break
answer = {'rows': rows, 'marked': (''.join(marked) + text[last:])[:400], 'replaced': ''}
if job['replace'] is not None:
    try:
        answer['replaced'] = rx.sub(re.sub(r'[$](\d+)', r'\\\1', job['replace']), text)[:400]
    except (re.error, IndexError) as e:
        answer = {'error': str(e)}
sys.stdout.buffer.write(json.dumps(answer, ensure_ascii=False).encode('utf-8'))
