package main

import (
	"errors"
	"io"
	"os"
	"syscall"
	"time"
	"unsafe"
)

type metrics struct {
	ChangedDirs int    `json:"changed_directories,omitempty"`
	Vanished    int    `json:"vanished_entries,omitempty"`
	Bytes       uint64 `json:"allocated_bytes"`
	Inodes      int    `json:"allocated_inodes"`
	Entries     int    `json:"entries_scanned"`
	Millis      int64  `json:"elapsed_ms"`
	Complete    bool   `json:"complete"`
}

type budget struct {
	remaining int
	deadline  time.Time
}
type inode struct{ dev, ino uint64 }
type seen map[inode]bool

const pathOnly = 0x200000

// openat2, Linux amd64. One path component per call. NO_XDEV also catches bind mounts.
func child(parent int, name string) (int, error) {
	p, err := syscall.BytePtrFromString(name)
	if err != nil {
		return -1, err
	}
	how := [3]uint64{pathOnly | syscall.O_CLOEXEC | syscall.O_NOFOLLOW, 0, 0x01 | 0x04 | 0x08}
	fd, _, errno := syscall.Syscall6(437, uintptr(parent), uintptr(unsafe.Pointer(p)), uintptr(unsafe.Pointer(&how)), unsafe.Sizeof(how), 0, 0)
	if errno != 0 {
		return -1, errno
	}
	return int(fd), nil
}

func scan(root int, b *budget, visited seen, excluded map[string]bool) (metrics, error) {
	// Only the background inventory supplies a mount exclusion map. Its
	// best-effort counters must never qualify as a complete admission sample.
	diagnostic := excluded != nil
	start := time.Now()
	var m metrics
	var walk func(int, string, int) error
	walk = func(fd int, path string, depth int) error {
		if depth > 64 || time.Now().After(b.deadline) || b.remaining <= 0 {
			return errors.New("scan budget")
		}
		b.remaining--
		m.Entries++
		var st syscall.Stat_t
		if err := syscall.Fstat(fd, &st); err != nil {
			return err
		}
		id := inode{st.Dev, st.Ino}
		if visited[id] {
			return nil
		}
		visited[id] = true
		if st.Blocks < 0 || uint64(st.Blocks) > (^uint64(0)-m.Bytes)/512 {
			return errors.New("block overflow")
		}
		m.Bytes += uint64(st.Blocks) * 512
		m.Inodes++
		if st.Mode&syscall.S_IFMT != syscall.S_IFDIR {
			return nil
		}
		d, err := syscall.Openat(fd, ".", syscall.O_RDONLY|syscall.O_DIRECTORY|syscall.O_CLOEXEC|syscall.O_NOFOLLOW, 0)
		if err != nil {
			return err
		}
		f := os.NewFile(uintptr(d), "directory")
		defer f.Close()
		for {
			names, e := f.Readdirnames(128)
			for _, n := range names {
				sub := path + "/" + n
				c, err := child(d, n)
				if err == syscall.ENOENT && diagnostic {
					m.Vanished++
					continue
				}
				if err == syscall.EXDEV && excluded[sub] {
					continue
				}
				if err != nil {
					return err
				}
				err = walk(c, sub, depth+1)
				syscall.Close(c)
				if err != nil {
					return err
				}
			}
			if e == io.EOF {
				break
			}
			if e != nil {
				return e
			}
		}
		var end syscall.Stat_t
		if err := syscall.Fstat(fd, &end); err != nil {
			return err
		}
		if end.Mtim != st.Mtim || end.Ctim != st.Ctim {
			if diagnostic {
				m.ChangedDirs++
				return nil
			}
			return errors.New("scan changed")
		}
		return nil
	}
	if err := walk(root, "", 0); err != nil {
		return metrics{}, err
	}
	m.Millis = time.Since(start).Milliseconds()
	m.Complete = m.ChangedDirs == 0 && m.Vanished == 0
	return m, nil
}
