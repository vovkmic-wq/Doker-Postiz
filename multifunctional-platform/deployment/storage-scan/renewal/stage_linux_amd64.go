package renewal

import (
	"bytes"
	"encoding/base64"
	"errors"
	"io"
	"os"
	"syscall"
)

var stageNames = []string{"cycle-pins", "renewal", "backup", "restore", "boundary", "owner-source", "owner-restored", "plan", "context"}
var badStage = errors.New("RENEWAL_STAGE_INVALID")
var ErrStageUnknown = errors.New("RENEWAL_STAGE_UNKNOWN")

type Staging struct {
	payload  []byte
	digest   string
	Sequence int64
}

// LoadStage checks the wire envelope after signing. The receiving verifier
// independently checks trust and the currently accepted predecessor.
func LoadStage(root *os.File, checkpoint string, seq int64, previous string) (Staging, error) {
	fail := func() (Staging, error) { return Staging{}, badStage }
	fd, e := syscall.Openat(int(root.Fd()), "final", syscall.O_NOFOLLOW|syscall.O_CLOEXEC|syscall.O_DIRECTORY|syscall.O_RDONLY, 0)
	if e != nil {
		return fail()
	}
	defer syscall.Close(fd)
	var ds syscall.Stat_t
	mid := mount(fd)
	if mid == "" || mid != mount(int(root.Fd())) || syscall.Fstat(fd, &ds) != nil || ds.Mode&0077 != 0 || ds.Uid != uint32(os.Geteuid()) {
		return fail()
	}
	files := map[string][]byte{}
	encoded := document{}
	for _, name := range stageNames {
		n, e := syscall.Openat(fd, name+".json", syscall.O_NOFOLLOW|syscall.O_CLOEXEC|syscall.O_NONBLOCK|syscall.O_RDONLY, 0)
		if e != nil {
			return fail()
		}
		f := os.NewFile(uintptr(n), name)
		defer f.Close()
		var st syscall.Stat_t
		if syscall.Fstat(n, &st) != nil || st.Mode&syscall.S_IFMT != syscall.S_IFREG || st.Uid != ds.Uid || st.Mode&0077 != 0 || st.Nlink != 1 || st.Size > 32768 || mount(n) != mid {
			return fail()
		}
		raw, err := io.ReadAll(io.LimitReader(f, 32769))
		if err != nil || int64(len(raw)) != st.Size || len(raw) == 0 {
			return fail()
		}
		files[name] = raw
		encoded[name] = base64.StdEncoding.EncodeToString(raw)
	}
	if !stageBound(files, checkpoint, seq, previous) {
		return fail()
	}
	payload := canonical(encoded)
	if len(payload) > 65536 {
		return fail()
	}
	return Staging{payload, digest(files["cycle-pins"]), seq + 1}, nil
}

func stageBound(f map[string][]byte, cp string, seq int64, prev string) bool {
	p, r, b, c := decode(f["cycle-pins"]), decode(f["renewal"]), decode(f["boundary"]), decode(f["context"])
	pins := object(p["pins"])
	fixed := object(c["fixed_pins"])
	parent, _ := p["previous_manifest_sha256"].(string)
	if !shaPattern.MatchString(parent) || c["previous_manifest_sha256"] != parent {
		return false
	}
	if !checkpointName.MatchString(cp) || seq < 12 || seq > 999999999 || !shaPattern.MatchString(prev) || p["instance_id"] != instance || p["profile"] != "news" || p["schema"] != "storage-cycle-pins-v3" || r["schema"] != "news-storage-renewal-v1" || c["schema"] != "news-storage-delegation-context-v1" ||
		number(p["sequence"]) != seq+1 || number(c["previous_pins_sequence"]) != seq || number(r["sequence"]) != number(c["previous_renewal_sequence"])+1 || number(p["renewal_sequence"]) != number(r["sequence"]) ||
		c["previous_renewal_sha256"] != prev || r["previous_sha256"] != prev || p["renewal_sha256"] != digest(f["renewal"]) || b["checkpoint_id"] != cp {
		return false
	}
	for _, name := range []string{"boundary", "plan", "backup", "restore"} {
		if digest(f[name]) != pins[name] {
			return false
		}
	}
	for _, name := range []string{"boundary", "plan", "policy", "readiness", "tables"} {
		if pins[name] == nil || !bytes.Equal(canonical(pins[name]), canonical(fixed[name])) {
			return false
		}
	}
	for _, name := range []string{"backup", "restore"} {
		if b[name+"_sha256"] != pins[name] || r[name+"_sha256"] != pins[name] {
			return false
		}
	}
	for _, name := range []string{"source", "restored"} {
		if b[name+"_owner_generation"] != digest(f["owner-"+name]) {
			return false
		}
	}
	return true
}

// Send calls the restricted staging operation exactly once. An ambiguous
// response must be reconciled against the remote digest by the caller.
func (s Staging) Send(send func([]byte) ([]byte, error)) (string, error) {
	if len(s.payload) == 0 || !shaPattern.MatchString(s.digest) {
		return "", badStage
	}
	raw, err := send(s.payload)
	if err != nil {
		return "", ErrStageUnknown
	}
	reply, e := bridge(raw)
	if e != nil || reply["digest"] != s.digest || (reply["state"] != "already_present" && reply["state"] != "staged") {
		return "", ErrStageUnknown
	}
	return reply["state"].(string), nil
}
