package prepare

import (
	"context"
	"database/sql"
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"reflect"
	"time"
)

// PGJournal is allocated once per observation. An interrupted attempt cannot
// be reconstructed from process memory or replayed after a lost commit reply.
type PGJournal struct {
	SelectiveReview bool
	v3              bool
	cluster         clusterClient
	sourcePolicies  map[string]obj
	distinct        map[string]string
	Events          *sql.DB
	ingestDays      int
	Store           RevisionStore
	Binding         HubBinding
	Evidence, Root  string
	// Revalidate must read the authoritative source observation and current
	// rights and return the evidence SHA, not a caller-supplied receipt.
	Revalidate func(context.Context, Task, HubBinding) (string, error)
	// ActiveReady reads the new digest prior to the locked Gate check.
	ActiveReady     func(context.Context) (string, error)
	task            Task
	id, dir, state  string
	index           int
	inFlight        string
	input           [32]byte
	answer          Raw
	repairAttempted bool
	review          Review
}

func (j *PGJournal) Selective() bool { return j.SelectiveReview }

var operations = []string{"language", "language_review", "classify", "draft", "verify"}

func (j *PGJournal) valid(ctx context.Context, t Task) error {
	if j.Events == nil || j.Store.Hub == nil || j.Store.Control == nil || j.Store.Leader == nil || j.Store.Gate == nil || j.Store.Replay == nil || j.Store.Now == nil || j.Revalidate == nil || j.ActiveReady == nil || !hash.MatchString(j.Evidence) || t.Source.ID != j.Binding.Material {
		return ErrScope
	}
	b, e := ReadRegistry(ctx, j.Store.Control, t, j.Binding.Source, j.Store.Native)
	if e != nil || !reflect.DeepEqual(b, j.Store.Binding) || !b.InScope(t.Source, j.Store.Now()) ||
		requiresFacts(j.Store.Native) && !factPermission(b, j.Store.Native) {
		return ErrScope
	}
	if sum, e := j.Revalidate(ctx, t, j.Binding); e != nil || sum != j.Evidence {
		return Reconcile
	}
	return j.Store.Leader.Check(ctx)
}
func (j *PGJournal) Claim(ctx context.Context, t Task) (string, error) {
	if j.id != "" || !filepath.IsAbs(j.Root) {
		return "", Reconcile
	}
	real, e := filepath.EvalSymlinks(j.Root)
	if e != nil || real != j.Root {
		return "", Reconcile
	}
	info, e := os.Stat(real)
	if e != nil || !info.IsDir() || info.Mode().Perm()&0077 != 0 {
		return "", Reconcile
	}
	if e = j.valid(ctx, t); e != nil {
		return "", e
	}
	id, e := BeginClaim(ctx, j.Events, j.Store.Leader, j.Store.Gate, t, j.Evidence)
	if e != nil {
		return "", e
	}
	if !journalID.MatchString(id) {
		return "", Unknown
	}
	j.task, j.id, j.state, j.dir = t, id, "claimed", filepath.Join(j.Root, id)
	if os.Mkdir(j.dir, 0700) != nil || syncDir(j.Root) != nil {
		return "", Unknown
	}
	return id, nil
}
func (j *PGJournal) fresh(ctx context.Context) (Task, error) {
	t := j.task
	if e := j.valid(ctx, t); e != nil {
		return Task{}, e
	}
	digest, e := j.ActiveReady(ctx)
	if e != nil || !hash.MatchString(digest) {
		return Task{}, ErrAdmission
	}
	t.Admission = digest
	return t, nil
}
func (j *PGJournal) guard(ctx context.Context, fn func() error) error {
	t, e := j.fresh(ctx)
	if e != nil {
		return e
	}
	return j.Store.Gate(ctx, t, func(data json.RawMessage) error {
		r := parseDoc(data)
		if r["operation"] != "new_preparation" || r["allowed"] != true || r["profile"] != "news" || r["instance_id"] != t.Instance || r["ready_sha256"] != t.Admission || !hash.MatchString(str(r["policy_sha256"])) || !hash.MatchString(str(r["snapshot_sha256"])) {
			return ErrAdmission
		}
		return fn()
	})
}
func (j *PGJournal) Attempt(ctx context.Context, id, op string, input [32]byte) error {
	repair := op == "repair" && !j.repairAttempted && j.index == 4
	if repair {
		v, i := repairPlan(j.task.Source, j.answer, j.v3)
		encoded, err := json.Marshal(v)
		if i < 0 || err != nil || sha(encoded) != fmt.Sprintf("%x", input) {
			return Unknown
		}
	}
	if id == "" || id != j.id || j.index >= len(operations) || j.inFlight != "" || (!repair && operations[j.index] != op) || j.index < 2 && j.state != "claimed" || j.index >= 2 && j.state != "model_started" {
		return Unknown
	}
	return j.guard(ctx, func() error {
		var state string
		e := j.Events.QueryRowContext(ctx, `SELECT state FROM editorial_news.prepare_claims WHERE instance_id=$1 AND observation_id=$2 AND claim_id=$3 AND profile_revision=$4 AND evidence_sha256=$5`, j.task.Instance, j.task.Observation, id, j.task.Revision, j.Evidence).Scan(&state)
		if e != nil || state != j.state {
			return Unknown
		}
		if e = record(j.dir, op+".intent.json", obj{"claim_id": id, "operation": op, "input_sha256": fmt.Sprintf("%x", input)}); e != nil {
			return Unknown
		}
		j.inFlight, j.input = op, input
		if repair {
			j.repairAttempted = true
		}
		return nil
	})
}
func (j *PGJournal) event(ctx context.Context, event string, details obj, result obj) error {
	t := j.task
	tx, e := j.Events.BeginTx(ctx, nil)
	if e != nil {
		return e
	}
	defer tx.Rollback()
	if e = CheckWritable(ctx, tx); e != nil {
		return e
	}
	var old string
	e = tx.QueryRowContext(ctx, `SELECT state FROM editorial_news.prepare_claims WHERE instance_id=$1 AND observation_id=$2 AND claim_id=$3 AND evidence_sha256=$4 AND profile_revision=$5 FOR UPDATE`, t.Instance, t.Observation, j.id, j.Evidence, t.Revision).Scan(&old)
	if e != nil || old != j.state {
		return Unknown
	}
	if event != "language_check" {
		details["from"] = old
		details["to"] = event
		var resultJSON any
		if result != nil {
			resultJSON = string(canon(result))
		}
		r, e := tx.ExecContext(ctx, `UPDATE editorial_news.prepare_claims SET state=$4,error_code=COALESCE($13,error_code),hub_job_id=COALESCE($5,hub_job_id),material_id=COALESCE($6,material_id),story_id=COALESCE($7,story_id),draft_id=COALESCE($8,draft_id),draft_revision=COALESCE($9,draft_revision),draft_sha256=COALESCE($10,draft_sha256),result=COALESCE($11::jsonb,result),updated_at=now() WHERE instance_id=$1 AND observation_id=$2 AND claim_id=$3 AND state=$12`,
			t.Instance, t.Observation, j.id, event, details["hub_job_id"], details["material_id"], details["story_id"], details["draft_id"], details["draft_revision"], details["draft_sha256"], resultJSON, old, details["error_code"])
		if e != nil {
			return e
		}
		if n, e := r.RowsAffected(); e != nil || n != 1 {
			return Unknown
		}
	}
	_, e = tx.ExecContext(ctx, `INSERT INTO editorial_news.prepare_claim_events(instance_id,observation_id,claim_id,event_type,payload) VALUES($1,$2,$3,$4,$5::jsonb)`, t.Instance, t.Observation, j.id, event, string(canon(details)))
	if e != nil {
		return e
	}
	if e = j.Store.Leader.Check(ctx); e != nil {
		return e
	}
	if tx.Commit() != nil {
		return Unknown
	}
	if event != "language_check" {
		j.state = event
	}
	return nil
}
func (j *PGJournal) Receipt(ctx context.Context, id, op string, raw []byte, c Completion) error {
	if id == "" || id != j.id || j.inFlight != op || op == "" || c.Text != sha(raw) || c.Contract != "opencode-completed-generation-v1" || len(c.Files) != 7 {
		return Unknown
	}
	if e := record(j.dir, op+".receipt.json", obj{"claim_id": id, "operation": op, "input_sha256": fmt.Sprintf("%x", j.input), "native_completion": c}); e != nil {
		return Unknown
	}
	switch op {
	case "language", "language_review":
		if diagnosticValid(raw) {
			result := parseDoc(raw)
			m := j.task.Source
			diagnosis := obj{"expected_language": "ru", "parser_signal": m.Language, "title": m.Title, "text": m.Text}
			model := Writer
			if op == "language_review" {
				model = Reviewer
			}
			result["result_sha256"] = sha(serializeHub(result))
			result["context_sha256"] = sha(serializeHub(diagnosis))
			result["model"] = model
			result["native_completion"] = c
			if e := j.event(ctx, "language_check", obj{"receipt": result}, nil); e != nil {
				return e
			}
		}
	case "draft":
		_ = json.Unmarshal(raw, &j.answer)
	case "repair":
		j.answer, _ = repairResult(j.task.Source, j.answer, raw, j.v3)
		j.inFlight = ""
		return nil
	case "verify":
		_ = json.Unmarshal(raw, &j.review)
	}
	j.index++
	if j.SelectiveReview && op == "language" {
		j.index++
	}
	j.inFlight = ""
	return nil
}
func (j *PGJournal) BoundMaterial(ctx context.Context, id string, t Task) (obj, error) {
	if id == "" || j.id != id || j.state != "claimed" || j.index != 2 || j.inFlight != "" || !reflect.DeepEqual(t, j.task) {
		return nil, Unknown
	}
	b := j.Binding
	var input []byte
	if j.ingestDays > 0 {
		if err := j.resolveClusters(ctx); err != nil {
			if err == ErrDuplicate || err == ErrCluster {
				state := "review_required"
				if err == ErrDuplicate {
					state = "duplicate"
				}
				if e := j.guard(ctx, func() error { return j.event(ctx, state, obj{"error_code": err.Error()}, nil) }); e != nil {
					return nil, e
				}
			}
			return nil, err
		}
	}
	e := j.guard(ctx, func() error {
		var create func(context.Context, *sql.Tx) error
		if j.ingestDays > 0 {
			create = j.ingest
		}
		if e := claimHub(ctx, j.Store.Hub, j.Store.Leader, b, t.Source, create); e != nil {
			if e == ErrDuplicate || e == ErrCluster {
				state := "review_required"
				if e == ErrDuplicate {
					state = "duplicate"
				}
				if err := j.event(ctx, state, obj{"error_code": e.Error()}, nil); err != nil {
					return err
				}
			}
			return e
		}
		if e := j.event(ctx, "bound", obj{"hub_job_id": b.Job, "story_id": b.Story, "material_id": b.Material}, nil); e != nil {
			return e
		}
		if e := j.Store.Hub.QueryRowContext(ctx, `SELECT row_to_json(m) FROM public.materials m WHERE id=$1 AND story_id=$2 AND published_at=$3`, b.Material, b.Story, float64(t.Source.Published.UnixMicro())/1e6).Scan(&input); e != nil {
			return e
		}
		return j.event(ctx, "model_started", obj{}, nil)
	})
	if e != nil {
		return nil, e
	}
	v := parseDoc(input)
	if v == nil {
		return nil, Reconcile
	}
	return v, nil
}
func (j *PGJournal) RejectDraft(ctx context.Context, id, code string) error {
	if id == "" || id != j.id || j.inFlight != "" || (j.state != "claimed" && j.state != "model_started") {
		return Unknown
	}
	switch code {
	case factsUnavailable, "NEWS_RU_LANGUAGE_PROTOCOL_INVALID", "NEWS_RU_CLASSIFICATION_NOT_ACCEPTED", "NEWS_RU_DRAFT_FOCUS_MISMATCH",
		"NEWS_RU_WRITER_REJECTED", "NEWS_RU_WRITER_GEOGRAPHY_MISMATCH", "NEWS_RU_DRAFT_RAW_INVALID", "NEWS_RU_DRAFT_QUOTE_INVALID", "NEWS_RU_QUALIFIER_CHANGED",
		"NEWS_RU_SENTENCE_COPIED", "NEWS_RU_DRAFT_BUDGET_EXCEEDED", "NEWS_RU_DURATION_CONFLICT":
		details := obj{"error_code": code}
		result := obj{
			"error_code": code, "publishable": false, "draft_created": false,
		}
		if j.v3 {
			details["editorial_status"] = "REJECT"
			result["editorial_status"] = "REJECT"
		}
		return j.event(ctx, "review_required", details, result)
	default:
		return Reconcile
	}
}

func (j *PGJournal) Finish(ctx context.Context, id, state string, d *Draft) error {
	if id == "" || id != j.id || j.inFlight != "" || state != "completed" && state != "review_required" || j.state != "claimed" && j.state != "model_started" {
		return Unknown
	}
	if d == nil {
		return Unknown
	}
	var route ReviewRoute
	expected := len(operations)
	if j.SelectiveReview {
		route = activeRoute(policyRoute(j.task.Source, *d, j.repairAttempted, j.v3))
		if route.Mode == "manual" {
			expected--
			if state != "review_required" || j.review.Verified || j.review.Issues != nil {
				return Unknown
			}
		}
		if route.Mode == "skipped" {
			expected--
			if state != "completed" || j.review.Verified || j.review.Issues != nil {
				return Unknown
			}
		}
	}
	if j.index != expected || j.state != "model_started" {
		return Unknown
	}
	checks := []string{}
	verdict := "ready"
	if state == "review_required" {
		checks = []string{"EDITOR_REVIEW_REQUIRED"}
		verdict = "review_required"
	}
	t, e := j.fresh(ctx)
	if e != nil {
		return e
	}
	rec, e := j.Store.StoreRevision(ctx, t, DraftCommit{j.Binding, t.Source, j.answer, *d, j.review, checks, route})
	if e != nil {
		return e
	}
	details := obj{"draft_id": rec.DraftID, "draft_revision": rec.Revision, "draft_sha256": rec.Digest}
	result := obj{"state": verdict, "draft_id": rec.DraftID, "draft_revision": rec.Revision, "draft_sha256": rec.Digest, "story_id": j.Binding.Story, "material_id": j.Binding.Material, "publishable": false, "quality_state": d.Decision, "checks": checks}
	if j.SelectiveReview {
		details["review_route"] = route
		result["review_route"] = route
		if j.v3 {
			status := "PASS"
			if state == "review_required" {
				status = "REVIEW_REQUIRED"
			} else if j.repairAttempted {
				status = "WARNING"
			}
			result["editorial_status"] = status
			details["editorial_status"] = status
		}
	}
	return j.event(ctx, state, details, result)
}

// Execute exactly one observation. Only a leader with a fresh session check
// may fence its own interrupted claim. A lost session leaves recovery to the
// next fenced reconciliation, never to the model.
func (j *PGJournal) Execute(ctx context.Context, models Models, t Task) error {
	if j.id != "" || j.Store.Now == nil || j.Store.Leader == nil || models == nil {
		return ErrScope
	}
	if requiresFacts(j.Store.Native) {
		c, ok := models.(*OpenCode)
		if !ok || !j.SelectiveReview || !c.v3 || !c.linked || !factPermission(j.Store.Binding, j.Store.Native) {
			return ErrScope
		}
		// Isolate the source-specific view from subsequent tasks on the same client.
		client := *c
		client.facts = factsForReading(t.Source)
		models = &client
	}
	j.cluster, _ = models.(clusterClient)
	if client, ok := models.(*OpenCode); ok {
		j.v3 = client.v3
		j.Store.Replay = func(ctx context.Context, tx *sql.Tx, d DraftCommit) error {
			return NativeReplay(j.Root, j.id, client, t, j.SelectiveReview, j.Store.Binding, j.Store.Native)(ctx, tx, d)
		}
	}
	w := Worker{j.Store.Leader, j, models, j.Store.Now}
	e := w.Prepare(ctx, t)
	if e == nil || j.id == "" {
		return e
	}
	if j.state == "claimed" || j.state == "bound" || j.state == "model_started" {
		cleanup, cancel := context.WithTimeout(context.WithoutCancel(ctx), 3*time.Second)
		defer cancel()
		if err := FenceInterrupted(cleanup, j.Events, j.Store.Leader, j.task, j.id, j.state); err != nil {
			return err
		}
		j.state = "blocked_unknown"
	}
	return e
}
