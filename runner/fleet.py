"""Validate fleet patches without evaluating the repository's code or build scripts."""
import ast
import json
from pathlib import PurePosixPath
import re
import tomllib
import yaml
from tree_sitter_languages import get_parser

GRAMMARS = dict(rs='rust', go='go', js='javascript', mjs='javascript', cjs='javascript',
                ts='typescript', tsx='tsx', jsx='javascript', rb='ruby', sh='bash',
                c='c', cpp='cpp', java='java', php='php', css='css', html='html',
                lua='lua', scala='scala', ex='elixir', exs='elixir')
FORMATS = set(GRAMMARS) | set('py yaml yml json toml'.split())
TEXT = set('md mdx rst txt sql xml svg kt kts swift vue svelte fish zsh tsx.in scss erb haml bsl clj dart pl proto graphQL conf ini properties envsample gitignore dockerfile makefile gemfile rakefile'.lower().split())

def safe(path):
    if not isinstance(path,str) or not re.fullmatch(r'[\w@+./-]{1,300}',path):
        return False
    parts=path.lower().split('/')
    return all(p and p not in ('.','..','.git','.ssh','.gnupg','.aws') and
               not re.search(r'^\.env|secret|credentials|private[-_]?key|password|\.pem$|\.key$',p)
               for p in parts) and parts[-1].split('.')[-1] in FORMATS|TEXT

def validate(files):
    logs=[]
    for path,text in sorted(files.items()):
        ext=PurePosixPath(path).name.lower().split('.')[-1]
        try:
            if not safe(path) or not text.strip() or '\x00' in text or not text.endswith('\n'):
                raise ValueError()
            mode='text only'
            if ext in GRAMMARS:
                mode='tree-sitter '+GRAMMARS[ext]
                if get_parser(GRAMMARS[ext]).parse(text.encode()).root_node.has_error:
                    raise ValueError()
            elif ext=='py':
                mode='Python compile'
                compile(text,path,'exec',dont_inherit=True)
            elif ext=='json':
                mode='JSON'
                json.loads(text)
            elif ext in ('yaml','yml'):
                mode='YAML syntax'
                for _ in yaml.parse(text,Loader=yaml.SafeLoader):pass
            elif ext=='toml':
                mode='TOML'
                tomllib.loads(text)
            logs.append(path+' OK ('+mode+')')
        except Exception as exc:
            return False, path+' failed: '+type(exc).__name__+' line '+str(getattr(exc,'lineno','?'))
    return True,'\n'.join(logs)

def check():
    assert not any(safe(x) for x in ('../src.py','/etc/passwd','x/.git/config.py','.env.py','secrets.yaml','a.txt\n'))
    for lang in set(GRAMMARS.values()):get_parser(lang)
    for path,text in [('src/app.py','x=1'),('src/a.ts','const x: number = 1;'),('lib.rs','fn main() {}'),('x.json','{}'),('a.md','# ABC'),('a.yml','a: true'),('go/main.go','package main')]:
        assert validate({path:text+'\n'})[0],path
    for path in ('a.py','a.ts','a.json','a.rs'):
        assert not validate({path:'{(\n'})[0],path
