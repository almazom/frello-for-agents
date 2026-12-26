"""Desktop integration. Only local project threads can receive a continuation."""
import json
from pathlib import Path
import subprocess as sp
from urllib.parse import unquote
import re


class Desktop:
    def __init__(self, config):
        self.config = config
        self.projects = config.get('projects', {})
        self.count = None

    def cli(self, group, cmd, *args, message=None):
        result = sp.run([str(Path(self.config['cli']).expanduser()), group, cmd,
                         '--base-dir', str(Path(self.config['baseDir']).expanduser()), *args],
                        text=True, input=message, capture_output=True, timeout=12, check=True)
        return result.stdout

    def threads(self, project):
        if project not in self.projects:
            return []
        pid = self.projects[project]['id']
        rows = json.loads(self.cli('thread','list','--project',pid,'--json'))
        return [dict(id=t['threadId'], title=t['title'], link=t['link'],
                     ready=not (t.get('waitingForInput') or t.get('settled') or t.get('blockedOnThreadWait'))
                     and t['status'] in ('completed','idle','failed','interrupted','cancelled'))
                for t in rows if t['projectId']==pid and
                re.fullmatch(r'https://app\.t3\.codes/threads/[\w-]+/[\w%:.-]+',t.get('link',''))]

    def linked(self, card):
        refs = set(card.get('threads') or [])
        return [t for t in self.threads(card['project']) if t['id'] in refs or
                t['link'] in refs or unquote(t['link']).replace('https://app.t3.codes/threads/',
                't3-thread://v2/') in refs]

    def decide(self, req, call):
        prior = call('get', {'id':req['id']})
        if not prior.get('pending') or prior['revision']!=req['revision']:
            raise ValueError()
        target = req.get('resume')
        if target and not any(t['id']==target and t['ready'] for t in self.linked(prior)):
            raise ValueError()
        card = call('decide',{k:req[k] for k in ('id','revision','choice','reply') if k in req})
        if target:
            # One send per committed revision. Never retry an ambiguous CLI timeout.
            message = (f"Решение владельца по кассете {card['id']} записано в Frello "
                       f"(revision {card['revision']}). Прочитай cassette_get. Проверь проект, "
                       "версию и решение. Если кассета свободна, продолжи согласованную работу "
                       "в рамках исходного поручения. Сохрани ограничения на внешние действия.")
            try:
                if not any(t['id']==target and t['ready'] for t in self.linked(card)):
                    card['dispatch']='busy'
                else:
                    self.cli('thread','send',target,'-',message=message)
                    card['dispatch']='sent'
            except Exception:
                card['dispatch']='unknown'
        return card

    def update_count(self, items):
        count = sum(bool(c.get('pending')) for c in items)
        if self.config.get('hub') and count != self.count:
            self.cli('project','rename',self.config['hub'],f'Кассеты · {count}')
            self.count = count
