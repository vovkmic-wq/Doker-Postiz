package prepare

import (
	"bytes"
	"context"
	"database/sql"
	"encoding/json"
	"reflect"
	"strconv"
	"strings"
	"time"
)

type RevisionReceipt struct {
	DraftID, Digest string
	Revision        int
	Publishable     bool
}
type DraftCommit struct {
	Binding  HubBinding
	Material Material
	Answer   Raw
	Draft    Draft
	Review   Review
	Checks   []string
	Route    ReviewRoute
}

// serializeHub reproduces config.fingerprint separators on the restricted
// draft payload. Punctuation inside strings must remain byte-exact.
func serializeHub(value any) []byte {
	v := parseDoc(canon(value))
	if v == nil {
		return nil
	}
	return hubSpacing(canon(v))
}
func hubSpacing(compact []byte) []byte {
	var buf bytes.Buffer
	in, escape := false, false
	for _, c := range compact {
		buf.WriteByte(c)
		if escape {
			escape = false
			continue
		}
		if in && c == '\\' {
			escape = true
			continue
		}
		if c == '"' {
			in = !in
		}
		if !in && (c == ',' || c == ':') {
			buf.WriteByte(' ')
		}
	}
	return buf.Bytes()
}

// Replay is required to verify the original generation rows against the
// candidate and its native journals inside this transaction. No new model call.
type Replay func(context.Context, *sql.Tx, DraftCommit) error

// RevisionStore rechecks the approved profile and a fresh snapshot just
// before entering the Hub transaction. Both connections are read-only
// except for the explicit Hub role.
type RevisionStore struct {
	Control, Hub *sql.DB
	Leader       Fence
	Binding      RegistryBinding
	Native       obj
	Gate         Gate
	Replay       Replay
	Now          func() time.Time
}

func (store RevisionStore) StoreRevision(ctx context.Context, t Task, d DraftCommit) (RevisionReceipt, error) {
	var result RevisionReceipt
	if store.Gate == nil || store.Now == nil || store.Replay == nil || store.Leader == nil || store.Control == nil || store.Hub == nil || !hash.MatchString(t.Admission) || !hash.MatchString(t.Observation) || t.Source != d.Material {
		return result, ErrScope
	}
	check := func() error {
		b, e := ReadRegistry(ctx, store.Control, t, d.Binding.Source, store.Native)
		if e != nil || !reflect.DeepEqual(b, store.Binding) || !b.InScope(d.Material, store.Now()) ||
			requiresFacts(store.Native) && !factPermission(b, store.Native) {
			return ErrScope
		}
		return store.Leader.Check(ctx)
	}
	if e := check(); e != nil {
		return result, e
	}
	e := store.Gate(ctx, t, func(receipt json.RawMessage) error {
		r := parseDoc(receipt)
		if r["allowed"] != true || r["operation"] != "new_preparation" || r["instance_id"] != t.Instance || r["profile"] != "news" || r["ready_sha256"] != t.Admission || !hash.MatchString(str(r["policy_sha256"])) || !hash.MatchString(str(r["snapshot_sha256"])) {
			return ErrAdmission
		}
		var e error
		result, e = storeRevision(ctx, store.Hub, store.Leader, d, store.Replay, check)
		return e
	})
	if e != nil {
		return RevisionReceipt{}, e
	}
	if result.DraftID == "" {
		return RevisionReceipt{}, ErrAdmission
	}
	return result, nil
}

// The reviewer sees one claim per sentence. Hub validates each quote as an
// exact substring, so non-contiguous evidence needs one row per fragment.
func hubClaims(m Material, d Draft) ([]Claim, error) {
	if len(d.Support) == 0 {
		return d.Claims, nil
	}
	if len(d.Support) != len(d.Claims) {
		return nil, Reconcile
	}
	parts, err := numberedSource(m.Text, false)
	if err != nil {
		return nil, err
	}
	var result []Claim
	for i, refs := range d.Support {
		c := d.Claims[i]
		if c.MaterialID != m.ID || c.Text == "" || !strings.Contains(d.Body, c.Text) || len(refs) == 0 || len(refs) > 3 {
			return nil, Reconcile
		}
		var quotes []string
		seen := map[int]bool{}
		for _, ref := range refs {
			if seen[ref.ID] || ref.Quote == "" || strings.TrimSpace(parts[strconv.Itoa(ref.ID)]) != ref.Quote || strings.Count(m.Text, ref.Quote) != 1 {
				return nil, Reconcile
			}
			seen[ref.ID] = true
			quotes = append(quotes, ref.Quote)
			result = append(result, Claim{c.Text, ref.Quote, c.MaterialID})
		}
		if strings.Join(quotes, "\n") != c.Quote {
			return nil, Reconcile
		}
	}
	return result, nil
}

func storeRevision(ctx context.Context, db *sql.DB, leader Fence, d DraftCommit, replay Replay, check func() error) (RevisionReceipt, error) {
	var empty RevisionReceipt
	b, m := d.Binding, d.Material
	manual := d.Route.Mode == "manual"
	if manual && (len(d.Checks) != 1 || d.Checks[0] != "EDITOR_REVIEW_REQUIRED") {
		return empty, Reconcile
	}
	skip := d.Route.Mode == "skipped" || manual
	if d.Route != (ReviewRoute{}) && !matchesPolicyRoute(m, d.Draft, d.Route) {
		return empty, Reconcile
	}
	if skip && (d.Review.Verified || d.Review.Issues != nil) {
		return empty, Reconcile
	}
	if replay == nil || leader == nil || d.Checks == nil || b.Material == "" || b.Config == "" || b.Story == "" || b.Job == "" || m.ID != b.Material || d.Draft.Sources == nil || len(d.Draft.Sources) != 1 || d.Draft.Sources[0] != m.ID || (!skip && d.Review.Issues == nil) {
		return empty, Reconcile
	}
	projected, e := replayProjection(m, d.Answer, strings.HasPrefix(d.Route.Reason, selectiveV3+":"))
	if e != nil || !reflect.DeepEqual(projected, d.Draft) {
		return empty, Reconcile
	}
	if !skip && !d.Review.Verified || len(d.Review.Issues) != 0 || d.Draft.Decision != "accept" {
		if len(d.Checks) == 0 {
			return empty, Reconcile
		}
	}
	for _, reason := range d.Checks {
		if strings.TrimSpace(reason) == "" {
			return empty, Reconcile
		}
	}
	payload := parseDoc(canon(d.Draft))
	if payload == nil {
		return empty, Reconcile
	}
	payload["checks"] = d.Checks
	if len(d.Draft.Support) > 0 {
		claims, err := hubClaims(m, d.Draft)
		if err != nil {
			return empty, err
		}
		payload["claims"] = claims
	}
	if d.Route != (ReviewRoute{}) {
		payload["review_route"] = d.Route
	}
	serialized := serializeHub(payload)
	if serialized == nil {
		return empty, Reconcile
	}
	tx, e := db.BeginTx(ctx, &sql.TxOptions{Isolation: sql.LevelSerializable})
	if e != nil {
		return empty, e
	}
	defer tx.Rollback()
	if e = CheckWritable(ctx, tx); e != nil {
		return empty, e
	}
	var found string
	e = tx.QueryRowContext(ctx, `SELECT id FROM public.materials m WHERE id=$1 AND story_id=$2 AND source_id=$3 AND external_id=$4 AND url=$5 AND title=$6 AND text=$7 AND published_at=$8
 AND NOT EXISTS(SELECT FROM public.materials WHERE story_id=$2 AND id<>$1)
 AND NOT EXISTS(SELECT FROM public.drafts WHERE story_id=$2 AND channel_id='main')
 FOR UPDATE`, m.ID, b.Story, b.Source, b.ExternalID, m.URL, m.Title, m.Text, float64(m.Published.UnixMicro())/1e6).Scan(&found)
	if e != nil {
		return empty, Reconcile
	}
	if e = replay(ctx, tx, d); e != nil {
		return empty, e
	}
	state := "review_pending"
	if d.Draft.Decision == "reject" {
		state = "rejected"
	}
	var id string
	e = tx.QueryRowContext(ctx, `INSERT INTO public.drafts(id,channel_id,story_id,revision,state,current,config_id,scheduled_at,commercial)
 VALUES(gen_random_uuid()::text,'main',$1,1,$2,$3::json,$4,NULL,false) RETURNING id`, b.Story, state, string(serialized), b.Config).Scan(&id)
	if e != nil {
		return empty, e
	}
	if _, e = tx.ExecContext(ctx, `INSERT INTO public.draft_revisions(id,draft_id,revision,payload,config_id)
 VALUES(gen_random_uuid()::text,$1,1,$2::json,$3)`, id, string(serialized), b.Config); e != nil {
		return empty, e
	}
	var actual []byte
	if e = tx.QueryRowContext(ctx, `SELECT r.payload FROM public.drafts d JOIN public.draft_revisions r ON d.id=r.draft_id AND d.revision=r.revision AND d.config_id=r.config_id
 WHERE d.id=$1 AND d.revision=1 AND d.current::jsonb=r.payload::jsonb AND d.state=$2 AND d.scheduled_at IS NULL AND NOT d.commercial`, id, state).Scan(&actual); e != nil || !bytes.Equal(serializeHub(parseDoc(actual)), serialized) {
		return empty, Reconcile
	}
	audit, _ := json.Marshal(obj{"reasons": d.Checks})
	if _, e = tx.ExecContext(ctx, `INSERT INTO public.audit_events(id,actor,action,entity,details,at)
 VALUES(gen_random_uuid()::text,'editor','draft',$1,$2::json,$3)`, id, string(audit), float64(time.Now().UnixMicro())/1e6); e != nil {
		return empty, e
	}
	e = tx.QueryRowContext(ctx, `UPDATE public.jobs SET state='succeeded',error=NULL,owner=NULL,lease_until=0
 WHERE key=$1 AND id=$2 AND subject_id=$3 AND config_id=$4 AND kind='edit' AND state='blocked_unknown' AND attempts=1 AND owner IS NULL AND lease_until=0 RETURNING id`,
		"edit:main:"+b.Story+":"+b.Config, b.Job, b.Story, b.Config).Scan(&found)
	if e != nil {
		return empty, Unknown
	}
	if e = check(); e != nil {
		return empty, e
	}
	if tx.Commit() != nil {
		return empty, Unknown
	}
	return RevisionReceipt{id, sha(serialized), 1, false}, nil
}
