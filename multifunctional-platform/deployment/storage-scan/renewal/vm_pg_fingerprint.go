package renewal

import (
	"bufio"
	"bytes"
	"context"
	"crypto/sha256"
	"encoding/binary"
	"encoding/hex"
	"errors"
	"io"
	"os"
	"os/exec"
	"regexp"
	"slices"
	"time"
)

var (
	pgDBName         = regexp.MustCompile("^[a-z_][a-z0-9_]{0,62}$")
	pgDumpIO         = errors.New("STORAGE_RESTORE_POSTGRES_IO_FAILED")
	pgBadHeader      = errors.New("STORAGE_CAPTURE_POSTGRES_BAD_HEADER")
	pgSourceMismatch = errors.New("STORAGE_RESTORE_POSTGRES_SOURCE_FINGERPRINT_MISMATCH")
	pgMismatch       = errors.New("STORAGE_RESTORE_POSTGRES_CONTENT_MISMATCH")
	pgUnterminated   = errors.New("STORAGE_RESTORE_POSTGRES_COPY_UNTERMINATED")
)

// HashPostgresLogicalDump hashes the exact SQL stream, including its header.
func HashPostgresLogicalDump(sql io.Reader) (string, error) {
	var header [2]byte
	if _, e := io.ReadFull(sql, header[:]); e != nil || string(header[:]) != "--" {
		return "", pgBadHeader
	}
	h := sha256.New()
	h.Write(header[:])
	if _, e := io.Copy(h, sql); e != nil {
		return "", pgDumpIO
	}
	return hex.EncodeToString(h.Sum(nil)), nil
}

func PostgresLogicalFingerprint(ctx context.Context, containerID, database string, timeoutSeconds int) (string, error) {
	if !validPin.MatchString(containerID) || !pgDBName.MatchString(database) || timeoutSeconds < 1 || timeoutSeconds > 300 {
		return "", errors.New("STORAGE_CAPTURE_POSTGRES_PLAN_INVALID")
	}
	for _, key := range []string{"DOCKER_HOST", "DOCKER_CONTEXT", "DOCKER_TLS", "DOCKER_TLS_VERIFY", "DOCKER_CERT_PATH"} {
		if os.Getenv(key) != "" {
			return "", errors.New("DOCKER_LOCATOR_OVERRIDE_FORBIDDEN")
		}
	}
	ctx, cancel := context.WithTimeout(ctx, time.Duration(timeoutSeconds)*time.Second)
	defer cancel()
	cmd := exec.CommandContext(ctx, "/usr/bin/docker", "--host=unix:///var/run/docker.sock", "exec", containerID, "sh", "-ec",
		`exec pg_dump -w --lock-wait-timeout=2000 --create --restrict-key=VM113CheckpointFingerprintV1 -U "${POSTGRES_USER:-postgres}" -- "$1"`, "fingerprint", database)
	cmd.Env = []string{"PATH=/usr/bin:/bin", "HOME=/nonexistent"}
	failed := errors.New("STORAGE_CAPTURE_POSTGRES_DUMP_FAILED")
	out, e := cmd.StdoutPipe()
	if e != nil {
		return "", failed
	}
	if cmd.Start() != nil {
		out.Close()
		return "", failed
	}
	pin, e := HashPostgresLogicalDump(out)
	if e != nil {
		cancel()
		out.Close()
	}
	exit := cmd.Wait()
	if e != nil {
		return "", e
	}
	if exit != nil {
		return "", failed
	}
	return pin, nil
}

// Unlink immediately so even interrupted checks leave no named SQL files.
func pgScratch(dir string) (*os.File, error) {
	if dir == "" {
		return nil, pgDumpIO
	}
	f, e := os.CreateTemp(dir, ".pg-compare-*")
	if e != nil {
		return nil, pgDumpIO
	}
	if os.Remove(f.Name()) != nil {
		f.Close()
		return nil, pgDumpIO
	}
	return f, nil
}

// Rows remain on disk. A small cached prefix avoids disk reads for most
// comparisons. Arbitrarily long common prefixes are compared in chunks.
type pgRow struct {
	Start, Size int64
	Prefix      [24]byte
}
type pgRows struct {
	dir  string
	src  *os.File
	buf  []pgRow
	runs [64]*os.File
	a, b [32768]byte
	err  error
}

func (s *pgRows) compare(x, y pgRow) int {
	if c := bytes.Compare(x.Prefix[:], y.Prefix[:]); c != 0 {
		return c
	}
	for offset := int64(len(x.Prefix)); offset < min(x.Size, y.Size); {
		n := min(int64(len(s.a)), min(x.Size, y.Size)-offset)
		if _, e := s.src.ReadAt(s.a[:n], x.Start+offset); e != nil {
			s.err = pgDumpIO
			return 0
		}
		if _, e := s.src.ReadAt(s.b[:n], y.Start+offset); e != nil {
			s.err = pgDumpIO
			return 0
		}
		if c := bytes.Compare(s.a[:n], s.b[:n]); c != 0 {
			return c
		}
		offset += n
	}
	if x.Size < y.Size {
		return -1
	}
	if x.Size > y.Size {
		return 1
	}
	return 0
}

func (s *pgRows) emit(out io.Writer, r pgRow) error {
	if r.Size <= int64(len(r.Prefix)) {
		_, e := out.Write(r.Prefix[:r.Size])
		return e
	}
	if _, e := io.CopyBuffer(out, io.NewSectionReader(s.src, r.Start, r.Size), s.a[:]); e != nil {
		return e
	}
	return nil
}

// Store sorted runs of fixed-size references. At most one run at each
// binary level is retained, independently of the size of the COPY block.
func (s *pgRows) spill() (err error) {
	slices.SortFunc(s.buf, s.compare)
	if s.err != nil {
		return s.err
	}
	run, e := pgScratch(s.dir)
	if e != nil {
		return e
	}
	defer func() {
		if err != nil {
			run.Close()
		}
	}()
	if binary.Write(run, binary.LittleEndian, s.buf) != nil {
		return pgDumpIO
	}
	if _, e = run.Seek(0, 0); e != nil {
		return pgDumpIO
	}
	s.buf = s.buf[:0]
	for i, prev := range s.runs {
		if prev == nil {
			s.runs[i] = run
			return nil
		}
		merged, e := s.merge(prev, run)
		if e != nil {
			return e
		}
		prev.Close()
		run.Close()
		s.runs[i] = nil
		run = merged
	}
	return pgDumpIO
}

func (s *pgRows) merge(x, y *os.File) (*os.File, error) {
	f, e := pgScratch(s.dir)
	if e != nil {
		return nil, e
	}
	w := bufio.NewWriterSize(f, 65536)
	a, b := bufio.NewReader(x), bufio.NewReader(y)
	var left, right pgRow
	read := func(r *bufio.Reader, dst *pgRow) error { return binary.Read(r, binary.LittleEndian, dst) }
	l, r := read(a, &left), read(b, &right)
	for l == nil || r == nil {
		if r != nil || l == nil && s.compare(left, right) <= 0 {
			if binary.Write(w, binary.LittleEndian, left) != nil {
				f.Close()
				return nil, pgDumpIO
			}
			l = read(a, &left)
		} else {
			if binary.Write(w, binary.LittleEndian, right) != nil {
				f.Close()
				return nil, pgDumpIO
			}
			r = read(b, &right)
		}
	}
	if s.err != nil || l != io.EOF || r != io.EOF || w.Flush() != nil {
		f.Close()
		return nil, pgDumpIO
	}
	if _, e = f.Seek(0, 0); e != nil {
		f.Close()
		return nil, pgDumpIO
	}
	return f, nil
}

func (s *pgRows) close() {
	for i, r := range s.runs {
		if r != nil {
			r.Close()
			s.runs[i] = nil
		}
	}
}
func (s *pgRows) flush(out io.Writer) error {
	if !slices.ContainsFunc(s.runs[:], func(f *os.File) bool { return f != nil }) {
		slices.SortFunc(s.buf, s.compare)
		if s.err != nil {
			return s.err
		}
		for _, row := range s.buf {
			if e := s.emit(out, row); e != nil {
				return e
			}
		}
		s.buf = s.buf[:0]
		return nil
	}
	if len(s.buf) > 0 {
		if e := s.spill(); e != nil {
			return e
		}
	}
	var run *os.File
	defer func() {
		if run != nil {
			run.Close()
		}
	}()
	for i, r := range s.runs {
		if r == nil {
			continue
		}
		if run == nil {
			run = r
		} else {
			m, e := s.merge(run, r)
			if e != nil {
				return e
			}
			run.Close()
			r.Close()
			run = m
		}
		s.runs[i] = nil
	}
	if run == nil {
		return nil
	}
	reader := bufio.NewReader(run)
	for {
		var row pgRow
		e := binary.Read(reader, binary.LittleEndian, &row)
		if e == io.EOF {
			return nil
		}
		if e != nil {
			return pgDumpIO
		}
		if e = s.emit(out, row); e != nil {
			return e
		}
	}
}

// Split like bytes.splitlines(keepends=True): LF, CR and CRLF. Long
// lines are returned in fragments, retaining the final CR across reads.
func pgSplit(data []byte, atEOF bool) (int, []byte, error) {
	if len(data) == 0 {
		return 0, nil, nil
	}
	i := bytes.IndexAny(data, "\r\n")
	if i < 0 {
		return len(data), data, nil
	}
	if data[i] == '\r' {
		if i+1 == len(data) && !atEOF {
			if i == 0 {
				return 0, nil, nil
			}
			return i, data[:i], nil
		}
		if i+1 < len(data) && data[i+1] == '\n' {
			i++
		}
	}
	return i + 1, data[:i+1], nil
}

func pgOrder(src *os.File, dir string, out io.Writer) error {
	if _, e := src.Seek(0, 0); e != nil {
		return pgDumpIO
	}
	rows := pgRows{dir: dir, src: src}
	defer rows.close()
	scanner := bufio.NewScanner(src)
	scanner.Split(pgSplit)
	var row pgRow
	inCopy := false
	finish := func(ending int64) error {
		body := row.Size - ending
		if !inCopy && body >= 17 && string(row.Prefix[:5]) == "COPY " {
			var suffix [12]byte
			if _, e := src.ReadAt(suffix[:], row.Start+body-12); e != nil {
				return pgDumpIO
			}
			inCopy = string(suffix[:]) == " FROM stdin;"
		} else if inCopy {
			if body != 2 || string(row.Prefix[:2]) != "\\." {
				rows.buf = append(rows.buf, row)
				if len(rows.buf) >= 32768 {
					return rows.spill()
				}
				return nil
			}
			if e := rows.flush(out); e != nil {
				return e
			}
			inCopy = false
		}
		return rows.emit(out, row)
	}
	for scanner.Scan() {
		b := scanner.Bytes()
		if row.Size < int64(len(row.Prefix)) {
			copy(row.Prefix[row.Size:], b)
		}
		row.Size += int64(len(b))
		if last := b[len(b)-1]; last == '\r' || last == '\n' {
			ending := int64(1)
			if bytes.HasSuffix(b, []byte("\r\n")) {
				ending = 2
			}
			if e := finish(ending); e != nil {
				return e
			}
			row = pgRow{Start: row.Start + row.Size}
		}
	}
	if scanner.Err() != nil {
		return pgDumpIO
	}
	if row.Size > 0 {
		if e := finish(0); e != nil {
			return e
		}
	}
	if inCopy {
		return pgUnterminated
	}
	return nil
}

type pgExact struct {
	expected io.Reader
	buf      [32768]byte
	mismatch bool
}

func (v *pgExact) Write(p []byte) (int, error) {
	n := len(p)
	for len(p) > 0 && !v.mismatch {
		size := min(len(p), len(v.buf))
		_, e := io.ReadFull(v.expected, v.buf[:size])
		if e != nil && e != io.EOF && e != io.ErrUnexpectedEOF {
			return 0, pgDumpIO
		}
		v.mismatch = e != nil || !bytes.Equal(p[:size], v.buf[:size])
		p = p[size:]
	}
	return n, nil
}

func pgCanonical(input io.Reader, dir, expected string, archive bool, out io.Writer) (string, error) {
	file, e := pgScratch(dir)
	if e != nil {
		return "", e
	}
	defer file.Close()
	h := sha256.New()
	if _, e = io.Copy(io.MultiWriter(file, h), input); e != nil {
		return "", pgDumpIO
	}
	pin := hex.EncodeToString(h.Sum(nil))
	if archive {
		var header [2]byte
		if _, e = file.ReadAt(header[:], 0); e != nil || string(header[:]) != "--" || pin != expected {
			return "", pgSourceMismatch
		}
	}
	w := bufio.NewWriterSize(out, 65536)
	if e = pgOrder(file, dir, w); e != nil {
		return "", e
	}
	if w.Flush() != nil {
		return "", pgDumpIO
	}
	return pin, nil
}

func VerifyPostgresLogicalRestore(archiveSQL, restoredSQL io.Reader, sourceFingerprintSHA256, scratch string) (map[string]string, error) {
	canonicalSQL, e := pgScratch(scratch)
	if e != nil {
		return nil, e
	}
	defer canonicalSQL.Close()
	h := sha256.New()
	src, e := pgCanonical(archiveSQL, scratch, sourceFingerprintSHA256, true, io.MultiWriter(canonicalSQL, h))
	if e != nil {
		return nil, e
	}
	if _, e = canonicalSQL.Seek(0, 0); e != nil {
		return nil, pgDumpIO
	}
	check := &pgExact{expected: canonicalSQL}
	restored, e := pgCanonical(restoredSQL, scratch, "", false, check)
	if e != nil {
		return nil, e
	}
	if check.mismatch {
		return nil, pgMismatch
	}
	if _, e = canonicalSQL.Read(check.buf[:1]); e != io.EOF {
		if e != nil {
			return nil, pgDumpIO
		}
		return nil, pgMismatch
	}
	return map[string]string{"source_fingerprint_sha256": src, "restored_raw_sha256": restored, "verified_content_sha256": hex.EncodeToString(h.Sum(nil)), "comparison": "postgres-copy-row-order-v1"}, nil
}
