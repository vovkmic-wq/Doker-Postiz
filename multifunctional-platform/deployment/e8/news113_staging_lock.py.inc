import time
for attempt in range(41):
    try:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        break
    except BlockingIOError:
        if attempt==40:raise
        time.sleep(0.25)
assert os.path.samestat(os.fstat(lock.fileno()),os.stat(lock.name,follow_symlinks=False))
assert base.is_mount() and d.resolve()==d and d.stat().st_dev==base.stat().st_dev
assert s.getoutput('systemctl is-active news113-full-checkpoint.service')=='inactive'
assert s.getoutput('docker inspect news-ru-vm113-live-rss-news-poll-worker-1 --format "{{.Image}}"').strip()==img
