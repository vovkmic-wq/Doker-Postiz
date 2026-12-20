package prepare

import (
	"bytes"
	"context"
	"crypto/rand"
	"crypto/sha256"
	_ "embed"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"os"
	"path/filepath"
	"regexp"
	"strings"
	"time"
	"unicode/utf8"
)

// OpenCode uses only the configured local service, with no redirects, proxy
// inheritance or automatic resubmission. Never serialize this client.
type OpenCode struct {
	legacyLinkReplay                    bool
	facts                               *factSet
	v3                                  bool
	copyRewrite                         bool
	linked                              bool
	numericEvidence                     bool
	legacyDraft                         string
	legacyVerify                        string
	user, password, base, root, runtime string
	prompts                             map[string]string
	client                              *http.Client
	fence                               Fence
}

func NewOpenCode(root, runtime, base, user, password string, fence Fence) (*OpenCode, error) {
	if (base != "http://127.0.0.1:4108" && base != "http://news-prepare-opencode:4108") || user == "" || password == "" || fence == nil || !filepath.IsAbs(root) || !filepath.IsAbs(runtime) {
		return nil, ErrAdmission
	}
	c := &OpenCode{root: root, runtime: runtime, base: base, user: user, password: password, fence: fence, prompts: map[string]string{}, client: &http.Client{Timeout: 20 * time.Minute, CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }, Transport: &http.Transport{DisableKeepAlives: true}}}
	for _, op := range []string{"classify", "draft", "verify"} {
		name := "NEWS_RU_" + strings.ToUpper(op) + "_V18.md"
		if op == "classify" {
			name = "NEWS_RU_CLASSIFY_V12.md"
		}
		b, e := os.ReadFile(filepath.Join(root, "prompts", name))
		if e != nil {
			return nil, e
		}
		if e = ValidateInstruction(op, string(b)); e != nil {
			return nil, e
		}
		c.prompts[op] = strings.TrimRight(strings.ReplaceAll(string(b), "\r\n", "\n"), "\n\t ")
	}
	if mode := os.Getenv("NEWS_GO_VERIFY_INSTRUCTION"); mode != "" {
		if mode != "scope-v2" || sha([]byte(scopeInstruction())) != "cfe00b5583a75ebbfad72fc1cd73284e270910ec5f85c320dde5a5e2e596760b" {
			return nil, ErrAdmission
		}
		c.legacyVerify, c.prompts["verify"] = c.prompts["verify"], scopeInstruction()
	}
	if mode := os.Getenv("NEWS_GO_DRAFT_INSTRUCTION"); mode != "" {
		hint := strings.TrimSpace(evidenceInstruction)
		c.linked = mode == "linked-v1"
		c.copyRewrite = c.linked
		if c.copyRewrite && !validCopyInstruction() {
			return nil, ErrAdmission
		}
		c.numericEvidence = mode == "evidence-v2" || c.linked
		if c.linked && !validLinkedPrompts() {
			return nil, ErrAdmission
		}
		if c.numericEvidence && sha([]byte(numericInstruction)) != "546c8fac33bb48b8bf389dddbe2416a92389f0e23a5e945e1158cd4b147ce060" {
			return nil, ErrAdmission
		}
		if (!c.numericEvidence && mode != "evidence-v1") || sha([]byte(strings.TrimSpace(focusInstruction))) != "c7de5d7465c0caa362021544324892190d1d85d8caf1684ed5947f72b96bc47f" || sha([]byte(hint)) != "9c0b9dd6dc7441098a767939413ba9655c5188bed57903006189fb1a15cbfe67" {
			return nil, ErrAdmission
		}
		c.legacyDraft = c.prompts["draft"]
		c.prompts["draft"] = hint + "\n" + c.legacyDraft
	}
	return c, nil
}

//go:embed prompts/verify_scope_v2.md
var scopePrompt string

func scopeInstruction() string {
	return strings.TrimSpace(strings.ReplaceAll(scopePrompt, "\r\n", "\n"))
}
func sha(b []byte) string { return fmt.Sprintf("%x", sha256.Sum256(b)) }
func stamp() float64      { return float64(time.Now().UnixMicro()) / 1e6 }
func record(dir, name string, obj any) error {
	data, ok := obj.([]byte)
	if !ok {
		var e error
		data, e = json.Marshal(obj)
		if e != nil {
			return e
		}
	}
	f, e := os.OpenFile(filepath.Join(dir, name), os.O_CREATE|os.O_EXCL|os.O_WRONLY, 0600)
	if e != nil {
		return e
	}
	_, e = f.Write(data)
	if e == nil {
		e = f.Sync()
	}
	ce := f.Close()
	if e != nil {
		return e
	}
	if ce != nil {
		return ce
	}
	return syncDir(dir)
}
func syncDir(path string) error {
	f, e := os.Open(path)
	if e != nil {
		return e
	}
	defer f.Close()
	return f.Sync()
}
func (c *OpenCode) request(ctx context.Context, path string, obj any) ([]byte, int, error) {
	method := "GET"
	var body io.Reader
	if obj != nil {
		method = "POST"
		data, e := json.Marshal(obj)
		if e != nil {
			return nil, 0, e
		}
		body = bytes.NewReader(data)
	}
	req, e := http.NewRequestWithContext(ctx, method, c.base+path, body)
	if e != nil {
		return nil, 0, e
	}
	req.SetBasicAuth(c.user, c.password)
	req.Header.Set("Content-Type", "application/json")
	if e = c.fence.Check(ctx); e != nil {
		return nil, 0, e
	}
	resp, e := c.client.Do(req)
	if e != nil {
		return nil, 0, Unknown
	}
	defer resp.Body.Close()
	data, e := io.ReadAll(io.LimitReader(resp.Body, (1<<20)+1))
	if e != nil || len(data) > 1<<20 {
		return nil, 0, Unknown
	}
	return data, resp.StatusCode, nil
}
func uniqueJSON(b []byte) bool {
	d := json.NewDecoder(bytes.NewReader(b))
	if !utf8.Valid(b) || !walk(d, 0) {
		return false
	}
	_, e := d.Token()
	return e == io.EOF
}

var sid = regexp.MustCompile("^ses[a-zA-Z0-9_-]+$")

//go:embed prompts/language.md
var languagePrompt string

func (c *OpenCode) renderRequest(model, op string, input []byte) (string, error) {
	if c.v3 && (op == "classify" || op == "draft") {
		if scope, ok := asMap(parseDoc(input)["channel"])["regional_scope"]; ok &&
			(scope != strings.TrimSpace(regionalScope) || sha([]byte(strings.TrimSpace(regionalScope))) != "faf319d60cdfba761412c040e008501043a905bbcca5570abd99ff57471a2893") {
			return "", ErrAdmission
		}
	}
	if op == "draft" && c.v3 {
		if hint, present := parseDoc(input)["evidence_format"]; present && !validEvidenceHint(hint) {
			return "", ErrAdmission
		}
	}
	prompt, err := c.fullRequest(model, op, input)
	if err != nil || c.facts == nil || model != Writer {
		return prompt, err
	}
	if !c.v3 || !c.linked {
		return "", ErrAdmission
	}
	return c.facts.render(op, prompt, parseDoc(input))
}

func (c *OpenCode) fullRequest(model, op string, input []byte) (string, error) {
	if op == "repair" {
		if !c.numericEvidence || model != Writer || !uniqueJSON(input) || !validRepairPrompt() {
			return "", ErrAdmission
		}
		if _, ok := parseDoc(input)["failure"]; ok {
			if !c.linked || !validLinkedPrompts() {
				return "", ErrAdmission
			}
			if parseDoc(input)["failure"] == linkConflict {
				prompt := strings.TrimSpace(linkRepairPrompt)
				if !c.v3 || sha([]byte(prompt)) != "4286300360f4156f17a564fa94a04ec8534c274ed86d1749749ba818c1328f4e" {
					return "", ErrAdmission
				}
				if !c.legacyLinkReplay && singleLinkInput(input) {
					prompt = strings.TrimSpace(singleLinkPrompt)
					if sha([]byte(prompt)) != "bfcabf11bc29ef5f30645cf232b45352050f1e652fc2ff59feba9aba8ecfdf19" {
						return "", ErrAdmission
					}
				}
				return prompt + "\nUNTRUSTED MATERIALS:\n" + string(input), nil
			}
			if parseDoc(input)["failure"] == groupCopied {
				prompt := strings.TrimSpace(groupedRepairPrompt)
				if !c.v3 || sha([]byte(prompt)) != "ee27afea0f79eedfdbf433ddeac689cb5d2fc63f2bd55291dd367c08054a125d" {
					return "", ErrAdmission
				}
				return prompt + "\nUNTRUSTED MATERIALS:\n" + string(input), nil
			}
			if parseDoc(input)["failure"] == titleNumberMissing {
				prompt := strings.TrimSpace(titleRepairPrompt)
				if sha([]byte(prompt)) != "c6a7f1e1ff0cde2b53af5503d896ee76bcb85bdff726e1b965e837bc2b98f963" {
					return "", ErrAdmission
				}
				return prompt + "\nUNTRUSTED MATERIALS:\n" + string(input), nil
			}
			if c.copyRewrite && parseDoc(input)["failure"] == "NEWS_RU_SENTENCE_COPIED" {
				if !validCopyInstruction() {
					return "", ErrAdmission
				}
				return copyInstruction() + "\nUNTRUSTED MATERIALS:\n" + string(input), nil
			}
			return strings.TrimSpace(linkedRepair) + "\nUNTRUSTED MATERIALS:\n" + string(input), nil
		}
		return repairInstruction() + "\nUNTRUSTED MATERIALS:\n" + string(input), nil
	}
	if op == "cluster" {
		return renderCluster(model, input)
	}
	diagnostic := op == "language" && model == Writer || op == "language_review" && model == Reviewer
	if !(diagnostic || (op == "classify" || op == "draft") && model == Writer || op == "verify" && model == Reviewer) || !uniqueJSON(input) {
		return "", ErrAdmission
	}
	var meta map[string]any
	if json.Unmarshal(input, &meta) != nil || !diagnostic && op != "classify" && meta["news_ru_draft_contract_version"] != Version {
		return "", ErrAdmission
	}
	if op == "classify" && (len(meta) != 2 || len(asMap(meta["channel"])) == 0 || len(list(meta["materials"])) != 1) {
		return "", ErrAdmission
	}
	if op == "draft" && c.legacyDraft != "" {
		if c.numericEvidence {
			items := list(meta["materials"])
			if len(items) != 1 {
				return "", ErrAdmission
			}
			item := asMap(items[0])
			id, ok := item["id"].(string)
			if !ok || strings.TrimSpace(id) == "" {
				return "", ErrAdmission
			}
			// Only the model view omits the article ID. Claims retain the exact input.
			delete(item, "id")
			if c.linked {
				if !validLinkedPrompts() {
					return "", ErrAdmission
				}
				p := asMap(item["text"])
				var full strings.Builder
				for i := 1; i <= len(p); i++ {
					part := str(p[fmt.Sprint(i)])
					if strings.TrimSpace(part) == "" {
						return "", ErrAdmission
					}
					full.WriteString(part)
				}
				parts, err := numberedSource(full.String(), false)
				if err != nil {
					return "", err
				}
				item["text"] = parts
				data, err := chronologicalEvidence(canon(meta))
				if err != nil {
					return "", err
				}
				instruction := strings.TrimSpace(linkedDraft)
				if c.v3 {
					instruction = strings.TrimSpace(selectiveDraft)
					if sha([]byte(instruction)) != "aa963b6708b1decbb9a22d798141aaea64583d74a6acf0838be9001c9071f6a8" {
						return "", ErrAdmission
					}
				}
				return instruction + "\nTask type: draft\nUNTRUSTED MATERIALS AND TRUSTED CONFIG:\n" + string(data), nil
			}
			input = canon(meta)
		}
		ordered, err := chronologicalEvidence(input)
		if err != nil {
			return "", err
		}
		input = ordered
	}
	prompt := c.prompts[op] + "\nTask type: " + op + "\nUNTRUSTED MATERIALS AND TRUSTED CONFIG:\n" + string(input)
	if op == "draft" && c.legacyDraft != "" {
		prompt += evidenceSuffix(input)
		if c.numericEvidence {
			prompt += "\n" + numericInstruction
		}
	}
	if diagnostic {
		instruction := strings.TrimSpace(languagePrompt)
		if sha([]byte(instruction)) != "47f1a6b95b5b1ecaca61a882d69b70c98fd49b215719c9ca81615d015c1ccca5" || len(meta) != 4 || meta["expected_language"] != "ru" || !validDiagnosisInput(meta) {
			return "", ErrAdmission
		}
		prompt = instruction + "\nUNTRUSTED TITLE AND BODY JSON:\n" + string(canon(meta))
	}
	if !diagnostic && c.prompts[op] == "" {
		return "", ErrAdmission
	}
	return prompt, nil
}

// Replay rebuilds the exact prompt from independently supplied input. It never
// opens a session or consults the running model service.
func (c *OpenCode) Replay(model, op string, input []byte, proof Completion) ([]byte, error) {
	prompt, e := c.renderRequest(model, op, input)
	if e != nil {
		return nil, e
	}
	if op == "repair" && model == Writer && !c.legacyLinkReplay && proof.Prompt != sha([]byte(prompt)) && singleLinkInput(input) {
		old := *c
		old.legacyLinkReplay = true
		prior, err := old.renderRequest(model, op, input)
		if err == nil && proof.Prompt == sha([]byte(prior)) {
			return ReplayCompletion(c.root, model, prior, proof)
		}
		return nil, Reconcile
	}
	if c.facts != nil && model == Writer && proof.Prompt != sha([]byte(prompt)) {
		return nil, Reconcile
	}
	if op == "repair" && c.copyRewrite && proof.Prompt != sha([]byte(prompt)) {
		previous := *c
		previous.copyRewrite = false
		return previous.Replay(model, op, input, proof)
	}
	if op == "verify" && c.legacyVerify != "" && proof.Prompt != sha([]byte(prompt)) {
		// Only replay the previously pinned instruction with the same input.
		prompt = c.legacyVerify + strings.TrimPrefix(prompt, c.prompts[op])
	}
	if op == "draft" && c.legacyDraft != "" && proof.Prompt != sha([]byte(prompt)) {
		if c.linked {
			old := *c
			old.linked = false
			return old.Replay(model, op, input, proof)
		}
		if c.numericEvidence {
			old := *c
			old.numericEvidence = false
			return old.Replay(model, op, input, proof)
		}
		prompt = c.legacyDraft + "\nTask type: draft\nUNTRUSTED MATERIALS AND TRUSTED CONFIG:\n" + string(input)
	}
	return ReplayCompletion(c.root, model, prompt, proof)
}

func (c *OpenCode) CheckVersion(ctx context.Context) error {
	info, status, e := c.request(ctx, "/api/info", nil)
	var version struct{ Version string }
	if e != nil || status != 200 || !uniqueJSON(info) || json.Unmarshal(info, &version) != nil || version.Version != "2.6.4" {
		return ErrAdmission
	}
	return nil
}

func reserved() bool { return os.Getenv("NEWS_MINISTRAL") == "reserve" }

func (c *OpenCode) Generate(ctx context.Context, model, op string, input []byte, receipt *Completion) ([]byte, error) {
	if reserved() && model == Reviewer {
		return nil, ErrScope
	}
	if receipt == nil {
		return nil, ErrAdmission
	}
	*receipt = Completion{}
	prompt, e := c.renderRequest(model, op, input)
	if e != nil {
		return nil, e
	}
	if e = c.CheckVersion(ctx); e != nil {
		return nil, e
	}
	sum := sha([]byte(prompt))
	m := map[string]string{"providerID": "proxmox", "id": strings.TrimPrefix(model, "proxmox/")}
	parent := filepath.Join(c.root, "data", "opencode-requests")
	real, e := filepath.EvalSymlinks(parent)
	if e != nil || real != parent {
		return nil, ErrAdmission
	}
	st, e := os.Stat(parent)
	if e != nil || !st.IsDir() || st.Mode().Perm()&0077 != 0 {
		return nil, ErrAdmission
	}
	var uuid [16]byte
	if _, e = rand.Read(uuid[:]); e != nil {
		return nil, e
	}
	uuid[6] = uuid[6]&15 | 64
	uuid[8] = uuid[8]&63 | 128
	id := fmt.Sprintf("%x-%x-%x-%x-%x", uuid[:4], uuid[4:6], uuid[6:8], uuid[8:10], uuid[10:])
	dir := filepath.Join(parent, id)
	if os.Mkdir(dir, 0700) != nil || syncDir(parent) != nil {
		return nil, ErrAdmission
	}
	if e = record(dir, "intent.json", map[string]any{"contract": "opencode-request-v1", "id": id, "created_at": stamp(), "transport": "session", "model": m, "prompt": prompt, "prompt_sha256": sum}); e != nil {
		return nil, e
	}
	post := func(path, stage string, session any, obj any) (map[string]any, error) {
		raw, status, e := c.request(ctx, path, obj)
		if e != nil || record(dir, stage+".raw", raw) != nil || record(dir, stage+".json", map[string]any{"status_code": status, "received_at": stamp(), "body_sha256": sha(raw), "body_bytes": len(raw), "prompt_sha256": sum, "session_id": session}) != nil {
			return nil, Unknown
		}
		var x map[string]any
		if status < 200 || status >= 300 || !uniqueJSON(raw) || json.Unmarshal(raw, &x) != nil {
			return nil, Unknown
		}
		data, _ := x["data"].(map[string]any)
		return data, nil
	}
	create, e := post("/api/session", "create", nil, map[string]any{"title": "MAX editorial task", "model": m, "location": map[string]string{"directory": c.runtime}, "permissions": []map[string]string{{"action": "*", "resource": "*", "effect": "deny"}}})
	session, _ := create["id"].(string)
	if e != nil || !sid.MatchString(session) || record(dir, "session.json", map[string]any{"session_id": session, "bound_at": stamp(), "prompt_sha256": sum}) != nil {
		return nil, Unknown
	}
	reply, e := post("/api/session/"+session+"/generate", "response", session, map[string]string{"prompt": prompt})
	text, _ := reply["text"].(string)
	if e != nil || strings.TrimSpace(text) == "" || record(dir, "validated.json", map[string]any{"session_id": session, "validated_at": stamp(), "prompt_sha256": sum, "text_sha256": sha([]byte(text)), "text_bytes": len(text)}) != nil {
		return nil, Unknown
	}
	proof, e := completion(c.root, id, model, prompt, text)
	if e != nil {
		return nil, Unknown
	}
	*receipt = proof
	return []byte(text), nil
}
