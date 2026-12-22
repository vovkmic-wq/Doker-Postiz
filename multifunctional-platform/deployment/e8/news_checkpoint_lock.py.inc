import time

for attempt in range(5):
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        break
    except BlockingIOError:
        if attempt == 4:
            raise
        time.sleep(0.25)
if not os.path.samestat(os.fstat(lock.fileno()), os.stat(lock.name, follow_symlinks=False)):
    raise RuntimeError("CHECKPOINT_LOCK_CHANGED")
