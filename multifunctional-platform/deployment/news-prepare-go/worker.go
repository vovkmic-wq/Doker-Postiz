package prepare

import (
	"context"
	"crypto/sha256"
	"database/sql"
	"database/sql/driver"
	"encoding/json"
	"errors"
	"strings"
	"time"
)

// The advisory lock lives on one dedicated session shared with the Python role.
type Leader struct {
	conn *sql.Conn
	pid  int
}

const lockName = "max-postiz:news-prepare-leader:v1"

var Lost = errors.New("EDITORIAL_LEADERSHIP_LOST")

func Acquire(ctx context.Context, db *sql.DB) (*Leader, error) {
	c, e := db.Conn(ctx)
	if e != nil {
		return nil, e
	}
	l := &Leader{conn: c}
	var held bool
	e = c.QueryRowContext(ctx, "SELECT pg_backend_pid(),pg_try_advisory_lock(hashtextextended($1,0))", lockName).Scan(&l.pid, &held)
	if e != nil || !held || l.pid <= 0 {
		l.Close()
		return nil, Lost
	}
	return l, nil
}
func (l *Leader) Check(ctx context.Context) error {
	var held bool
	e := l.conn.QueryRowContext(ctx, `SELECT pg_backend_pid()=$2 AND EXISTS (
 SELECT 1 FROM pg_locks WHERE locktype='advisory' AND pid=pg_backend_pid() AND mode='ExclusiveLock'
 AND classid=((hashtextextended($1,0)>>32)&4294967295)::oid
 AND objid=(hashtextextended($1,0)&4294967295)::oid AND objsubid=1 AND granted)`, lockName, l.pid).Scan(&held)
	if e != nil || !held {
		return Lost
	}
	return nil
}
func (l *Leader) Close() {
	// Never return a locked PostgreSQL session to the pool.
	_ = l.conn.Raw(func(any) error { return driver.ErrBadConn })
	_ = l.conn.Close()
}

type Fence interface{ Check(context.Context) error }
type Task struct {
	Channel                                    map[string]any
	Instance, Observation, Admission, Revision string
	Source                                     Material
}
type Review struct {
	Verified bool     `json:"verified"`
	Issues   []string `json:"issues"`
}

func validDiagnosisInput(input map[string]any) bool {
	for _, name := range []string{"parser_signal", "title", "text"} {
		if s, ok := input[name].(string); !ok || (name != "parser_signal" && strings.TrimSpace(s) == "") {
			return false
		}
	}
	return true
}
func diagnosticValid(raw []byte) bool {
	var d struct {
		Language   string  `json:"language"`
		Confidence float64 `json:"confidence"`
		Code       string  `json:"reason_code"`
	}
	codes := map[string]string{"ru": "RU_CONFIRMED", "mixed": "MIXED", "non_ru": "NON_RUSSIAN", "uncertain": "UNCERTAIN"}
	return strictObject(raw, &d) && d.Confidence >= 0 && d.Confidence <= 1 && d.Code != "" && d.Code == codes[d.Language]
}

// Every transition must enforce the profile, current signed storage snapshot,
// rights, geography, dedup and exact claim in the same commit as the change.
type Journal interface {
	RejectDraft(context.Context, string, string) error
	Claim(context.Context, Task) (string, error)
	BoundMaterial(context.Context, string, Task) (obj, error)
	Attempt(context.Context, string, string, [32]byte) error
	Receipt(context.Context, string, string, []byte, Completion) error
	Finish(context.Context, string, string, *Draft) error
}
type Models interface {
	Generate(context.Context, string, string, []byte, *Completion) ([]byte, error)
}

var Unknown = errors.New("NEWS_PREPARE_INTERRUPTED_UNKNOWN")

type Worker struct {
	Leader  Fence
	Journal Journal
	Models  Models
	Now     func() time.Time
}

func (w Worker) Prepare(ctx context.Context, t Task) error {
	check := func() error {
		if err := w.Leader.Check(ctx); err != nil {
			return err
		}
		age := w.Now().Sub(t.Source.Published)
		if t.Instance == "" || t.Observation == "" || t.Admission == "" || t.Revision == "" || age < 0 || age >= 2*time.Hour {
			return errors.New("NEWS_PREPARE_INELIGIBLE")
		}
		return nil
	}
	if err := check(); err != nil {
		return err
	}
	id, e := w.Journal.Claim(ctx, t)
	if e != nil {
		return e
	}
	if id == "" {
		return Unknown
	}
	reject := func(code string) error {
		if err := check(); err != nil {
			return err
		}
		return w.Journal.RejectDraft(ctx, id, code)
	}
	finish := func(state string, d *Draft) error {
		if err := check(); err != nil {
			return err
		}
		return w.Journal.Finish(ctx, id, state, d)
	}
	// Any failure after committing an intent leaves it unresolved. The caller
	// must reconcile the original observation instead of issuing another request.
	call := func(model, op string, input any) ([]byte, error) {
		b, e := json.Marshal(input)
		if e != nil {
			return nil, e
		}
		if e = check(); e != nil {
			return nil, e
		}
		if e = w.Journal.Attempt(ctx, id, op, sha256.Sum256(b)); e != nil {
			return nil, e
		}
		if e = check(); e != nil {
			return nil, e
		}
		var proof Completion
		raw, e := w.Models.Generate(ctx, model, op, b, &proof)
		if e != nil || len(raw) == 0 || len(raw) > 65536 {
			return nil, Unknown
		}
		if e = check(); e != nil {
			return nil, e
		}
		if e = w.Journal.Receipt(ctx, id, op, raw, proof); e != nil {
			return nil, Unknown
		}
		return raw, nil
	}
	if c, ok := w.Models.(*OpenCode); ok && c.facts != nil && !c.facts.validFor(t.Source) {
		return reject(factsUnavailable)
	}
	diagnosis := map[string]any{"expected_language": "ru", "parser_signal": t.Source.Language, "title": t.Source.Title, "text": t.Source.Text}
	policy, ok := w.Journal.(interface{ Selective() bool })
	selective := ok && policy.Selective()
	if reserved() && !selective {
		return ErrScope
	}
	for _, step := range [][2]string{{Writer, "language"}, {Reviewer, "language_review"}} {
		if selective && step[0] == Reviewer {
			continue
		}
		raw, e := call(step[0], step[1], diagnosis)
		if e != nil {
			return e
		}
		// Record both opinions, including disagreements. Only malformed protocol blocks.
		if !diagnosticValid(raw) {
			return reject("NEWS_RU_LANGUAGE_PROTOCOL_INVALID")
		}
	}
	parts, e := Numbered(t.Source.Text)
	if e != nil {
		return reject(e.Error())
	}
	material, e := w.Journal.BoundMaterial(ctx, id, t)
	if e != nil {
		return e
	}
	if material["id"] != t.Source.ID || material["title"] != t.Source.Title || material["text"] != t.Source.Text || material["url"] != t.Source.URL {
		return Reconcile
	}
	q, ok := asMap(t.Channel["quality"])["min_relevance"].(float64)
	if !ok || !(q >= 0 && q <= 1) {
		return ErrScope
	}
	c, native := w.Models.(*OpenCode)
	v3 := native && c.v3 && selective
	channel := t.Channel
	if v3 {
		channel = regionalChannel(channel)
	}
	rawClass, e := call(Writer, "classify", obj{"channel": channel, "materials": []obj{material}})
	if e != nil {
		return e
	}
	var result struct {
		Relevance float64 `json:"relevance"`
		Decision  string  `json:"decision"`
		Reason    string  `json:"reason"`
	}
	if !strictObject(rawClass, &result) || result.Decision != "accept" || result.Relevance < q || result.Relevance > 1 || strings.TrimSpace(result.Reason) == "" {
		return reject("NEWS_RU_CLASSIFICATION_NOT_ACCEPTED")
	}
	request := draftContext(t.Source, parts, t.Channel)
	if v3 {
		request = selectiveDraftContext(t.Source, parts, t.Channel)
	}
	b, e := call(Writer, "draft", request)
	if e != nil {
		return e
	}
	var answer Raw
	if !strictObject(b, &answer) {
		return reject("NEWS_RU_DRAFT_RAW_INVALID")
	}
	if client, ok := w.Models.(interface{ usesFocus(map[string]string) bool }); ok && client.usesFocus(parts) && answer.Decision == "accept" && (len(answer.Segments) != 2 || answer.Segments[0].EvidenceID != 1 || answer.Segments[1].EvidenceID != 2) {
		return reject("NEWS_RU_DRAFT_FOCUS_MISMATCH")
	}
	if native && c.linked != (answer.Links != nil) {
		return reject("NEWS_RU_DRAFT_RAW_INVALID")
	}
	if answer.Decision == "reject" && len(answer.Reasons) > 0 && answer.Confidence >= 0 && answer.Confidence <= 1 {
		for _, reason := range answer.Reasons {
			if strings.TrimSpace(reason) == "" {
				return reject("NEWS_RU_DRAFT_RAW_INVALID")
			}
		}
		// The receipt retains the model's explanation. Keep free text out of error codes.
		if len(answer.Reasons) == 1 {
			switch answer.Reasons[0] {
			case "geography_mismatch", "недостаточная_связь_с_географией":
				return reject("NEWS_RU_WRITER_GEOGRAPHY_MISMATCH")
			}
		}
		return reject("NEWS_RU_WRITER_REJECTED")
	}
	draft, e := projectCurrent(t.Source, answer, v3)
	repaired := false
	if native && c.numericEvidence && e != nil && (c.linked || e.Error() == "NEWS_RU_SENTENCE_COPIED") {
		if input, idx := repairPlan(t.Source, answer, v3); idx >= 0 {
			// A link-only request needs the original fragments. A facts-only
			// writer may not receive them, even as a repair. Keep the refusal
			// before recording an attempt which cannot be executed.
			if c.facts != nil && input["failure"] == linkConflict {
				return reject(e.Error())
			}
			replacement, err := call(Writer, "repair", input)
			if err != nil {
				return err
			}
			changed, valid := repairResult(t.Source, answer, replacement, v3)
			if c.linked {
				candidate := answer
				if valid {
					candidate = changed
				}
				if _, failure := projectCurrent(t.Source, candidate, v3); failure != nil {
					if reserved() {
						return reject(failure.Error())
					}
					// Diagnostic review cannot override a failed fact check.
					candidate, _ = positionalLinks(candidate, v3)
					if _, err := call(Reviewer, "verify", disputeContext(t.Source, candidate, failure.Error())); err != nil {
						return err
					}
					return reject(failure.Error())
				}
			}
			if !valid {
				return reject("NEWS_RU_DRAFT_RAW_INVALID")
			}
			draft, e = projectCurrent(t.Source, changed, v3)
			repaired = true
			if e == nil && selective && !v3 && checkedRoute(t.Source, draft, repaired).Mode == "skipped" {
				return reject("NEWS_RU_SENTENCE_COPIED")
			}
		}
	}
	if e != nil {
		return reject(e.Error())
	}
	if native && !c.facts.supports(draft) {
		return reject(factsUnavailable)
	}
	if native && c.facts != nil && normal(draft.Title) == normal(t.Source.Title) {
		return reject("NEWS_RU_SENTENCE_COPIED")
	}
	if unsupportedSequence(t.Source, draft) {
		return reject("NEWS_RU_QUALIFIER_CHANGED")
	}
	if durationConflict(draft) {
		return reject("NEWS_RU_DURATION_CONFLICT")
	}
	if selective && policyRoute(t.Source, draft, repaired, v3).Mode == "skipped" {
		return finish("completed", &draft)
	}
	if reserved() {
		return finish("review_required", &draft)
	}
	r, e := call(Reviewer, "verify", reviewContext(t.Source, draft))
	if e != nil {
		return e
	}
	var review Review
	if !strictObject(r, &review) || !review.Verified || review.Issues == nil || len(review.Issues) != 0 {
		return finish("review_required", &draft)
	}
	return finish("completed", &draft)
}
