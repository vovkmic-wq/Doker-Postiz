# Offline integration for 0.15.28. Input: trusted wrapper bytes, before repinning.
# Recompute the file map and bridge pins separately. Never install on a mismatch.
dest='/usr/local/libexec/news113-vm-schedule-d0265dce'
digest='d0265dcedc4a6de222717c8e21e0878c3038393b619de763545df5ade6f43104'
def edit(data,base,inner):
 indent=' ' if inner else ''
 lines=data.decode().splitlines(keepends=True)
 start=lines.index(indent+'schedule={}\n')
 assert lines[start+3].strip()=="due=window['start']"
 body="""import hashlib as _hh,subprocess as _sp,pathlib as _pl,os as _os
_cli=_pl.Path('%s')
if _cli.resolve()!=_cli or _cli.stat().st_uid!=0 or _cli.stat().st_mode&511!=0o700 or _hh.sha256(_cli.read_bytes()).hexdigest()!='%s':raise RuntimeError('NEWS_SCHEDULE_BINARY_INVALID')
window=json.loads(_sp.check_output([str(_cli)],timeout=12))
_hash=_hh.sha256((%s/'pins/cycle-pins.json').read_bytes()).hexdigest()
if window['sequence']!=pins['sequence'] or window['manifest_sha256']!=_hash or window['checkpoint_id']!=json.loads((%s/'pins/backup.json').read_bytes())['checkpoint_id'] or window['action'] not in ('wait','start'):raise RuntimeError('NEWS_SCHEDULE_CHANGED')
due=datetime.datetime.fromisoformat(window['start'].replace('Z','+00:00'))
window['deadline']=datetime.datetime.fromisoformat(window['deadline'].replace('Z','+00:00'))"""%(dest,digest,base,base)
 if inner:
  body+="""\nif sys.argv[1:]==['run'] and _os.environ.get('NEWS_PREDECESSOR_SHA')!=_hash:raise RuntimeError('NEWS_PREDECESSOR_CHANGED')"""
 else:
  body+="""\n_os.environ['NEWS_PREDECESSOR_SHA']=_hash"""
 lines[start:start+4]=[indent+x+'\n' for x in body.splitlines()]
 text=''.join(lines)
 if inner:
  assert text.count(' if now<due:')==1
  text=text.replace(' if now<due:'," if window['action']=='wait' or now<due:")
  text=text.replace(" job.mkdir(mode=0o700,exist_ok=False)"," if _hh.sha256((b/'pins/cycle-pins.json').read_bytes()).hexdigest()!=_hash:raise RuntimeError('NEWS_PREDECESSOR_CHANGED')\n job.mkdir(mode=0o700,exist_ok=False)")
 else:
  assert text.count('if now>=due:')==1
  text=text.replace('if now>=due:',"if window['action']=='start':")
  text=text.replace("os.execv('/usr/bin/python3'", "if window['action']=='wait':print('WAITING',due.isoformat());raise SystemExit(0)\nos.execv('/usr/bin/python3'")
 return text.encode()
