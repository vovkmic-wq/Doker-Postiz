package prepare

import (
	"bytes"
	"encoding/json"
	"io"
	"os"
	"path/filepath"
	"regexp"
	"strings"
	"syscall"
	"unicode/utf8"
)

var journalID = regexp.MustCompile("^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$")
var journalNames = []string{"intent.json", "session.json", "create.json", "create.raw", "response.json", "response.raw", "validated.json"}

type Completion struct {
	Contract  string            `json:"contract"`
	Directory string            `json:"directory"`
	Prompt    string            `json:"prompt_sha256"`
	Text      string            `json:"text_sha256"`
	Files     map[string]string `json:"files"`
}

func readJournal(dir *os.File, name string) ([]byte, error) {
	fd, e := syscall.Openat(int(dir.Fd()), name, syscall.O_NOFOLLOW|syscall.O_CLOEXEC|syscall.O_RDONLY|syscall.O_NONBLOCK, 0)
	if e != nil {
		return nil, Reconcile
	}
	f := os.NewFile(uintptr(fd), name)
	defer f.Close()
	var s syscall.Stat_t
	if syscall.Fstat(fd, &s) != nil || s.Mode&syscall.S_IFMT != syscall.S_IFREG || s.Nlink != 1 || s.Mode&0077 != 0 || s.Size <= 0 || s.Size > 4<<20 {
		return nil, Reconcile
	}
	raw, e := io.ReadAll(io.LimitReader(f, 4<<20+1))
	if e != nil || int64(len(raw)) != s.Size || !utf8.Valid(raw) {
		return nil, Reconcile
	}
	return raw, nil
}
func collect(root, id string) (map[string][]byte, error) {
	if !filepath.IsAbs(root) || !journalID.MatchString(id) {
		return nil, Reconcile
	}
	base := filepath.Join(root, "data", "opencode-requests", id)
	real, e := filepath.EvalSymlinks(base)
	if e != nil || real != base {
		return nil, Reconcile
	}
	fd, e := syscall.Open(base, syscall.O_CLOEXEC|syscall.O_RDONLY|syscall.O_NOFOLLOW|syscall.O_DIRECTORY, 0)
	if e != nil {
		return nil, Reconcile
	}
	dir := os.NewFile(uintptr(fd), base)
	defer dir.Close()
	names, e := dir.Readdirnames(len(journalNames) + 1)
	if e != nil || len(names) != len(journalNames) {
		return nil, Reconcile
	}
	out := map[string][]byte{}
	for _, name := range journalNames {
		raw, e := readJournal(dir, name)
		if e != nil {
			return nil, e
		}
		out[name] = raw
	}
	return out, nil
}

// ReplayCompletion requires the independently pinned request and model.
// Replaying a journal never contacts OpenCode.
func ReplayCompletion(root, model, prompt string, c Completion) ([]byte, error) {
	id := filepath.Base(c.Directory)
	if c.Contract != "opencode-completed-generation-v1" || c.Directory != "data/opencode-requests/"+id || c.Prompt != sha([]byte(prompt)) || len(c.Files) != len(journalNames) || model != Reviewer && model != Writer {
		return nil, Reconcile
	}
	files, e := collect(root, id)
	if e != nil {
		return nil, e
	}
	docs := map[string]obj{}
	for _, name := range journalNames {
		if sha(files[name]) != c.Files[name] {
			return nil, Reconcile
		}
		// create.json contains one explicit null for the unbound session.
		b := files[name]
		if name == "create.json" {
			if bytes.Count(b, []byte(`"session_id":null`)) != 1 {
				return nil, Reconcile
			}
			b = bytes.Replace(b, []byte(`"session_id":null`), []byte(`"session_id":"unbound"`), 1)
		}
		v := parseDoc(b)
		if v == nil || strings.HasSuffix(name, ".json") && v["prompt_sha256"] != c.Prompt {
			return nil, Reconcile
		}
		docs[name] = v
	}
	request := docs["intent.json"]
	bound := str(docs["session.json"]["session_id"])
	if !sid.MatchString(bound) || request["id"] != id || request["contract"] != "opencode-request-v1" || request["transport"] != "session" || request["prompt"] != prompt || asMap(request["model"])["providerID"] != "proxmox" || asMap(request["model"])["id"] != strings.TrimPrefix(model, "proxmox/") || asMap(docs["create.raw"]["data"])["id"] != bound || docs["create.json"]["session_id"] != "unbound" || docs["response.json"]["session_id"] != bound || docs["validated.json"]["session_id"] != bound {
		return nil, Reconcile
	}
	for _, prefix := range []string{"create", "response"} {
		meta := docs[prefix+".json"]
		raw := files[prefix+".raw"]
		code := num(meta["status_code"])
		if code < 200 || code >= 300 || prefix == "response" && code != 200 || num(meta["body_bytes"]) != int64(len(raw)) || meta["body_sha256"] != sha(raw) {
			return nil, Reconcile
		}
	}
	text := str(asMap(docs["response.raw"]["data"])["text"])
	if text == "" || sha([]byte(text)) != c.Text || docs["validated.json"]["text_sha256"] != c.Text || num(docs["validated.json"]["text_bytes"]) != int64(len(text)) || !json.Valid([]byte(text)) {
		return nil, Reconcile
	}
	return []byte(text), nil
}
func completion(root, id, model, prompt, text string) (Completion, error) {
	c := Completion{"opencode-completed-generation-v1", "data/opencode-requests/" + id, sha([]byte(prompt)), sha([]byte(text)), map[string]string{}}
	files, e := collect(root, id)
	if e != nil {
		return Completion{}, e
	}
	for name, b := range files {
		c.Files[name] = sha(b)
	}
	if _, e = ReplayCompletion(root, model, prompt, c); e != nil {
		return Completion{}, e
	}
	return c, nil
}
