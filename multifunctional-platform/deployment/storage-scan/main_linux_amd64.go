package main

import (
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"runtime"
	"runtime/debug"
	"strings"
	"syscall"
	"time"
)

type volume struct{ path, device string }

var docker = volume{"/srv/editorial-containers", "8:16"}
var mounts = []volume{{"/", "8:1"}, docker, {"/srv/max-postiz-e1", "8:32"}, {"/srv/news-ru-checkpoint-archive", "8:48"}}

type row = map[string]any

func openDir(path string) (int, error) {
	flags := syscall.O_NOFOLLOW | syscall.O_DIRECTORY | syscall.O_CLOEXEC | pathOnly
	fd, e := syscall.Open("/", flags, 0)
	if e != nil {
		return -1, e
	}
	if path == "/" {
		return fd, nil
	}
	for _, part := range strings.Split(strings.TrimPrefix(path, "/"), "/") {
		next, e := syscall.Openat(fd, part, flags, 0)
		syscall.Close(fd)
		if e != nil {
			return -1, e
		}
		fd = next
	}
	return fd, nil
}
func mountID(fd int) (string, error) {
	info, e := os.ReadFile(fmt.Sprintf("/proc/self/fdinfo/%d", fd))
	if e != nil {
		return "", e
	}
	for _, l := range strings.Split(string(info), "\n") {
		if strings.HasPrefix(l, "mnt_id:") {
			return strings.TrimSpace(l[7:]), nil
		}
	}
	return "", errors.New("missing mount")
}
func check(fd int, v volume) (string, error) {
	id, e := mountID(fd)
	if e != nil {
		return "", e
	}
	data, e := os.ReadFile("/proc/self/mountinfo")
	if e != nil {
		return "", e
	}
	for _, l := range strings.Split(string(data), "\n") {
		f := strings.Fields(l)
		if len(f) > 6 && f[0] == id && f[2] == v.device && f[3] == "/" && f[4] == v.path {
			return id, nil
		}
	}
	return "", errors.New("mount mismatch")
}
func same(fd int, path string, v volume) error {
	other, e := openDir(path)
	if e != nil {
		return e
	}
	defer syscall.Close(other)
	a, e := check(fd, v)
	if e != nil {
		return e
	}
	b, e := check(other, v)
	if e != nil {
		return e
	}
	var x, y syscall.Stat_t
	if a != b || syscall.Fstat(fd, &x) != nil || syscall.Fstat(other, &y) != nil || x.Dev != y.Dev || x.Ino != y.Ino {
		return errors.New("changed")
	}
	return nil
}
func measure(v volume) (row, error) {
	fd, e := openDir(v.path)
	if e != nil {
		return nil, e
	}
	defer syscall.Close(fd)
	id, e := check(fd, v)
	if e != nil {
		return nil, e
	}
	var st syscall.Statfs_t
	if e = syscall.Fstatfs(fd, &st); e != nil {
		return nil, e
	}
	if st.Frsize <= 0 || st.Blocks == 0 || st.Files == 0 || st.Bavail > st.Bfree || st.Bfree > st.Blocks || st.Ffree > st.Files || st.Blocks > ^uint64(0)/uint64(st.Frsize) {
		return nil, errors.New("counters")
	}
	if e = same(fd, v.path, v); e != nil {
		return nil, e
	}
	size := uint64(st.Frsize)
	return row{"target": v.path, "device": v.device, "mount_id": id, "allocated_bytes": (st.Blocks - st.Bfree) * size, "allocated_inodes": st.Files - st.Ffree, "free_bytes": st.Bavail * size, "free_inodes": st.Ffree}, nil
}
func inventoryExclusions(path string, info []byte) (map[string]bool, error) {
	excluded := map[string]bool{}
	for _, l := range strings.Split(string(info), "\n") {
		f := strings.Fields(l)
		if len(f) < 7 || !strings.HasPrefix(f[4], path+"/") {
			continue
		}
		sep := strings.Index(l, " - ")
		if sep < 0 || !strings.HasPrefix(l[sep:], " - overlay ") || f[2] == docker.device {
			return nil, errors.New("unsafe mount")
		}
		excluded[strings.TrimPrefix(f[4], path)] = true
	}
	return excluded, nil
}

func inventory() (metrics, error) {
	path := docker.path + "/docker"
	fd, e := openDir(path)
	if e != nil {
		return metrics{}, e
	}
	defer syscall.Close(fd)
	if _, e = check(fd, docker); e != nil {
		return metrics{}, e
	}
	info, e := os.ReadFile("/proc/self/mountinfo")
	if e != nil {
		return metrics{}, e
	}
	excluded, e := inventoryExclusions(path, info)
	if e != nil {
		return metrics{}, e
	}
	m, e := scan(fd, &budget{2500000, time.Now().Add(480 * time.Second)}, seen{}, excluded)
	if e != nil {
		return metrics{}, e
	}
	return m, same(fd, path, docker)
}
func main() {
	runtime.GOMAXPROCS(1)
	debug.SetMemoryLimit(300 << 20)
	if len(os.Args) > 1 && os.Args[1] == "--config" {
		result, err := receipt(os.Args[1:])
		if err != nil {
			code := "STORAGE_HOST_INPUT_INVALID"
			if strings.HasPrefix(err.Error(), "STORAGE_HOST_") {
				code = err.Error()
			}
			fmt.Fprintln(os.Stderr, code)
			os.Exit(2)
		}
		if _, err = os.Stdout.Write(result); err != nil {
			os.Exit(1)
		}
		return
	}
	if len(os.Args) != 2 {
		os.Exit(2)
	}
	start := time.Now()
	out := row{"diagnostic_only": true}
	switch os.Args[1] {
	case "volumes":
		rows := []row{}
		for _, v := range mounts {
			r, e := measure(v)
			if e != nil {
				fmt.Fprintln(os.Stderr, "MOUNT_CHECK_FAILED", v.path)
				os.Exit(1)
			}
			rows = append(rows, r)
		}
		out["volumes"] = rows
	case "inventory":
		m, e := inventory()
		if e != nil {
			code := "INVENTORY_INCOMPLETE"
			switch {
			case errors.Is(e, syscall.EXDEV):
				code = "INVENTORY_UNEXPECTED_MOUNT"
			case errors.Is(e, syscall.EACCES):
				code = "INVENTORY_ACCESS_DENIED"
			case errors.Is(e, syscall.ENOENT):
				code = "INVENTORY_PATH_MISSING"
			case e.Error() == "scan budget":
				code = "INVENTORY_BUDGET"
			case e.Error() == "unsafe mount":
				code = "INVENTORY_MOUNT_POLICY"
			}
			fmt.Fprintln(os.Stderr, code)
			os.Exit(1)
		}
		out["metrics"] = m
	default:
		os.Exit(2)
	}
	out["elapsed_us"] = time.Since(start).Microseconds()
	out["observed_at"] = time.Now().UTC().Format(time.RFC3339)
	if json.NewEncoder(os.Stdout).Encode(out) != nil {
		os.Exit(1)
	}
	if m, ok := out["metrics"].(metrics); ok && !m.Complete {
		fmt.Fprintln(os.Stderr, "INVENTORY_CHANGED")
		os.Exit(3)
	}
}
