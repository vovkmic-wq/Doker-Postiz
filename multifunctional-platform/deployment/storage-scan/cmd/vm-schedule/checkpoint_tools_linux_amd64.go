package main

import (
	"bytes"
	"compress/zlib"
	"context"
	"errors"
	"os"
	"os/exec"
	"time"
)

// Transition adapter for the pinned 0.15.28 storage engines. Never call
// run_due here: scheduling, locking and one-shot receipts belong to Go.
const engineAdapter = `
import ast,sys,pathlib,hashlib
raw=pathlib.Path(sys.argv[1]).read_bytes()
if not __debug__ or hashlib.sha256(raw).hexdigest()!='3152e966463242e8361a6a207da0811370fdd18215392ce08dc978dfbf066868':
 raise SystemExit(2)
key=sys.argv[2]
src,=[ast.literal_eval(x.value) for x in ast.parse(raw).body if isinstance(x,ast.Assign) and getattr(x.targets[0],'id',None)==key]
if key!='CAPTURE_ENTRY' or hashlib.sha256(src.encode()).hexdigest()!='755ddbbebd9b5888f1ed520e6140e309bf0410941a6ac3cac5479f806057d23e':
 raise SystemExit(2)
sys.argv=['-c',*sys.argv[3:]]
exec(compile(src,'<engine>','exec'),{'__name__':'__main__'})
`

func prepareTool(revision int64, probe bool) ([]byte, error) {
	cp := "news-vm113-" + switchToken()[:12]
	pkg, report, e := livePackage(cp, revision, nil, probe)
	if e != nil || probe {
		return report, e
	}
	parent, e := switchDir(jobs, true)
	if e != nil {
		return nil, e
	}
	defer parent.Close()
	if e = os.Mkdir(jobs+"/"+cp, 0700); e != nil {
		return nil, e
	}
	dir, e := switchDir(jobs+"/"+cp, true)
	if e != nil {
		return nil, e
	}
	defer dir.Close()
	if e = restoreFile(dir, "package.json", pkg); e != nil {
		return nil, e
	}
	return report, parent.Sync()
}
func dryEngine(request []byte) ([]byte, error) {
	var input bytes.Buffer
	writer := zlib.NewWriter(&input)
	if _, e := writer.Write(request); e != nil {
		return nil, e
	}
	if e := writer.Close(); e != nil {
		return nil, e
	}
	ctx, cancel := context.WithTimeout(context.Background(), 135*time.Second)
	defer cancel()
	cmd := exec.CommandContext(ctx, "/usr/bin/python3", "-I", "-B", "-c", engineAdapter, inspectScript, "CAPTURE_ENTRY")
	cmd.Stdin = &input
	raw, e := cmd.Output()
	if e != nil || len(raw) > 65536 {
		return nil, errors.New("CHECKPOINT_PREPARE_FAILED")
	}
	return bytes.TrimSpace(raw), nil
}
func runEngine(request []byte, stopped func() error) ([]byte, error) {
	var input, output bytes.Buffer
	writer := zlib.NewWriter(&input)
	if _, e := writer.Write(request); e != nil {
		return nil, e
	}
	if e := writer.Close(); e != nil {
		return nil, e
	}
	if stopped == nil {
		return nil, badRead
	}
	args := []string{"-I", "-B", "-c", engineAdapter, inspectScript, "CAPTURE_ENTRY", "3", "4"}
	// The systemd unit bounds the overall duration. Do not interrupt writer recovery.
	cmd := exec.Command("/usr/bin/python3", args...)
	cmd.Stdin = &input
	cmd.Stdout = &output
	e := runFencedCapture(cmd, stopped)
	if e != nil || output.Len() > 5<<20 {
		return nil, errors.New("CHECKPOINT_ENGINE_FAILED")
	}
	return output.Bytes(), nil
}
