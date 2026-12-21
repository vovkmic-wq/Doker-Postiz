from hashlib import sha256

ORIGINAL = "9da6882fed27ca9acfd4be2a8e8c723b41854c4ede9bf6253394231c10282132"
RSS_IMAGE = "sha256:658c0a05790c90adc62c98ba6f7a632fed74c67fc6cd76613df4aa218142a48c"
RSS_RUNTIME = "fcd1231c1fc73e4346d9f394b864d3662365f1851e0b916798a25b01f6d8b514"


def render(original: bytes) -> bytes:
    """Bind the mixed rollout to its exact reader, image and policy."""
    if sha256(original).hexdigest() != ORIGINAL:
        raise ValueError("NEWS_COMPATIBILITY_BASE_CHANGED")
    source = original.decode()
    marker = " a=subprocess.run(argv+['-B','-c',probe,json.dumps(mods),op,pin]"
    if source.count(marker) != 1:
        raise ValueError("NEWS_COMPATIBILITY_PROBE_CHANGED")
    guard = f""" expected=mods
 if name=='news-ru-vm113-live-rss-news-poll-worker-1':
  reader=json.loads(subprocess.check_output(['docker','inspect',name]))[0]
  if reader['Image']!='{RSS_IMAGE}' or pin!='45dff11a10e30f85ab1dcf9665557b18d527972b4d2c30d63e8f2538fa51d8c5':
   raise RuntimeError('NEWS_RSS_BINDING_CHANGED')
  argv[2]=reader['Id']
  expected=dict(mods,**{{'storage_governance_runtime.py':'{RSS_RUNTIME}'}})
"""
    source = source.replace(
        marker, guard + marker.replace("json.dumps(mods)", "json.dumps(expected)")
    )
    source = source.replace(
        "assert digest()==pin",
        "assert json.loads(subprocess.check_output(['docker','inspect',reader['Name']]))[0]['Id']==reader['Id']\nassert digest()==pin",
    )
    compile(source, "news113-storage-compatibility", "exec")
    return source.encode()
