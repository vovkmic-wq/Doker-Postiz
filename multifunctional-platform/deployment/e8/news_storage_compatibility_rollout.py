from hashlib import sha256

ORIGINAL = "9da6882fed27ca9acfd4be2a8e8c723b41854c4ede9bf6253394231c10282132"
RSS_IMAGE = "sha256:4dbdfa10d0dd92af945f656354b7ae29dbe5304f6256ff2f218b6f1b8cec879c"
RSS_RUNTIME = "fcd1231c1fc73e4346d9f394b864d3662365f1851e0b916798a25b01f6d8b514"
STAGING_ORIGINAL = "1d3f8139f15033fc175aad6d1f6329481f9770467df495d417ba929d43f90639"
STAGING_IMAGE = "sha256:5e6f87e1694b1e7f1d2da985664ffddc1b640ecbc6b54db93fcdb756242b9881"


def render_staging(original: bytes) -> bytes:
    """Rebind only the previous staging image. Never run the maintenance job."""
    marker = f"img='{STAGING_IMAGE}'".encode()
    if sha256(original).hexdigest() != STAGING_ORIGINAL or original.count(marker) != 1:
        raise ValueError("NEWS_STAGING_BASE_CHANGED")
    candidate = original.replace(marker, f"img='{RSS_IMAGE}'".encode())
    compile(candidate, "news113-rss-staging", "exec")
    return candidate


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
