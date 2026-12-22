package renewal

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"os/exec"
	"reflect"
	"strings"
	"testing"
	"testing/iotest"
)

func TestPGLogicalPython(t *testing.T) {
	dir := t.TempDir()
	const script = `
import sys,json,hashlib,base64,pathlib
sys.path.insert(0,"../../e8")
import checkpoint_postgres_artifact as pg
def fake(argv,stdout,**kwargs):
    assert argv == ["docker","exec","a"*64,"sh","-ec",'exec pg_dump -w --lock-wait-timeout=2000 --create --restrict-key=VM113CheckpointFingerprintV1 -U "${POSTGRES_USER:-postgres}" -- "$1"',"fingerprint","db"]
    stdout.write(a)
for case in json.load(sys.stdin):
    a,b=map(base64.b64decode,case)
    pin=pg.postgres_logical_fingerprint(container_id="a"*64,database="db",scratch=pathlib.Path(sys.argv[1]),docker_cli=fake)
    try: print(json.dumps(pg.verify_postgres_logical_restore(archive_sql=a,restored_sql=b,source_fingerprint_sha256=pin)))
    except ValueError as e: print(json.dumps({"error":str(e)}))
`
	head := "-- sql\r\nCOPY t (i) FROM stdin;\n"
	end := "\\.\n"
	long := strings.Repeat("x", 70000)
	block := func(s string) string { return head + s + end }
	cases := [][2][]byte{}
	add := func(a, b string) { cases = append(cases, [2][]byte{[]byte(a), []byte(b)}) }
	add("-- header", "-- header")
	add(block("b\na\na\n"), block("a\nb\na\n"))
	add(block("b\na\na\n"), block("a\nb\n"))
	add(block("x\n")+block("y\n"), block("y\n")+block("x\n"))
	add(block("a\r\nb\r"), block("b\ra\r\n"))
	add(block("a\n"), block("a\r\n"))
	add(block(long+"B\n"+long+"A\n"), block(long+"A\n"+long+"B\n"))
	add(head+"a\n", head+"a\n")
	add(block("a\n"), head+"a\n")
	add(block("a\n")+"extra", block("a\n"))
	add(block("a\n"), block("a\n")+"extra")
	add("--\rCOPY t FROM stdin;\r\xff\r\x00\r\\.", "--\rCOPY t FROM stdin;\r\x00\r\xff\r\\.")
	add("--"+strings.Repeat("x", 4093)+"\r\n"+block("a\nb\n"), "--"+strings.Repeat("x", 4093)+"\r\n"+block("b\na\n"))
	var forward, reverse strings.Builder
	for i := 0; i < 100001; i++ {
		fmt.Fprintf(&forward, "%06d\n", i)
		fmt.Fprintf(&reverse, "%06d\n", 100000-i)
	}
	add(block(reverse.String()), block(forward.String()))
	data, e := json.Marshal(cases)
	if e != nil {
		t.Fatal(e)
	}
	cmd := exec.Command("python3", "-IB", "-c", script, dir)
	cmd.Stdin = bytes.NewReader(data)
	output, e := cmd.CombinedOutput()
	if e != nil {
		t.Fatal(e, string(output))
	}
	d := json.NewDecoder(bytes.NewReader(output))
	for i, pair := range cases {
		var want map[string]string
		if e = d.Decode(&want); e != nil {
			t.Fatal(i, e)
		}
		pin, e := HashPostgresLogicalDump(iotest.OneByteReader(bytes.NewReader(pair[0])))
		if e != nil || pin != digest(pair[0]) {
			t.Fatal(i, e)
		}
		got, e := VerifyPostgresLogicalRestore(bytes.NewReader(pair[0]), bytes.NewReader(pair[1]), pin, dir)
		if e != nil {
			got = map[string]string{"error": e.Error()}
		}
		if !reflect.DeepEqual(got, want) {
			t.Fatalf("case %d: %v != %v", i, got, want)
		}
	}
	files, e := os.ReadDir(dir)
	if e != nil || len(files) != 0 {
		t.Fatal("scratch not clean")
	}
}

func TestPGLogicalReject(t *testing.T) {
	dir := t.TempDir()
	for _, s := range []string{"", "-", "wrong"} {
		if _, e := HashPostgresLogicalDump(strings.NewReader(s)); !errors.Is(e, pgBadHeader) {
			t.Fatal(e)
		}
		if _, e := VerifyPostgresLogicalRestore(strings.NewReader(s), strings.NewReader(s), digest([]byte(s)), dir); !errors.Is(e, pgSourceMismatch) {
			t.Fatal(e)
		}
	}
	if _, e := VerifyPostgresLogicalRestore(strings.NewReader("--"), strings.NewReader("--"), digest(nil), dir); !errors.Is(e, pgSourceMismatch) {
		t.Fatal(e)
	}
	if _, e := VerifyPostgresLogicalRestore(iotest.ErrReader(errors.New("secret")), nil, "", dir); !errors.Is(e, pgDumpIO) {
		t.Fatal(e)
	}
	id := strings.Repeat("a", 64)
	t.Setenv("DOCKER_CONTEXT", "blocked")
	for _, tc := range []struct {
		id, db  string
		timeout int
	}{{"bad", "db", 1}, {id, "-d", 1}, {id, "db", 0}, {id, "db", 301}} {
		if _, e := PostgresLogicalFingerprint(context.Background(), tc.id, tc.db, tc.timeout); e == nil || e.Error() != "STORAGE_CAPTURE_POSTGRES_PLAN_INVALID" {
			t.Fatal(e)
		}
	}
	if _, e := PostgresLogicalFingerprint(context.Background(), id, "db", 30); e == nil || e.Error() != "DOCKER_LOCATOR_OVERRIDE_FORBIDDEN" {
		t.Fatal(e)
	}
}
