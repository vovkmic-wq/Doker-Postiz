package prepare

import (
	"bytes"
	"context"
	_ "embed"
	"path/filepath"
	"reflect"
	"strings"
	"time"
)

//go:embed prompts/NEWS_RU_CLUSTER_V1.md
var clusterInstruction string

func renderCluster(model string, input []byte) (string, error) {
	p := strings.TrimSpace(strings.ReplaceAll(clusterInstruction, "\r\n", "\n"))
	m := parseDoc(input)
	if model != Writer || sha([]byte(p)) != "90bbb9244fae57c485ffe3a14850b7a03485add70f2512681b3828cb20ef561c" || len(m) != 2 || strings.TrimSpace(str(m["candidate"])) == "" || strings.TrimSpace(str(m["material"])) == "" {
		return "", ErrAdmission
	}
	return p + "\nTask type: cluster\nUNTRUSTED MATERIALS AND TRUSTED CONFIG:\n" + string(input), nil
}

type clusterClient interface {
	Models
	Replay(string, string, []byte, Completion) ([]byte, error)
}

const recentStories = "SELECT id,text FROM public.stories WHERE created_at>=$1 ORDER BY created_at DESC,id LIMIT 20"

// The original edit job and its key both carry the configuration fingerprint.
// It covers every source, including fact_use. A change to this fingerprint
// cannot retroactively authorize sharing a historical story as full text.
const clusterOrigin = `SELECT count(*)=1 AND COALESCE(bool_and(
    s.text=$2 AND s.text_hash=$3 AND m.text=s.text AND m.text_hash=s.text_hash
    AND j.config_id=$4 AND j.key='edit:main:' || s.id || ':' || $4),false),
    COALESCE(min(m.source_id),''), COALESCE(min(m.url),'')
 FROM public.stories s
 JOIN public.materials m ON m.story_id=s.id
 JOIN public.jobs j ON j.subject_id=s.id AND j.kind='edit'
 WHERE s.id=$1`

func (j *PGJournal) clusterAllowed(ctx context.Context, id, body string) bool {
	if j.Binding.Config == "" || j.Store.Control == nil || j.Store.Hub == nil ||
		!reflect.DeepEqual(j.sourcePolicies[j.Binding.Source], j.Store.Native) {
		return false
	}
	var source, url string
	var exact bool
	if err := j.Store.Hub.QueryRowContext(ctx, clusterOrigin, id, body, textKey(body), j.Binding.Config).Scan(&exact, &source, &url); err != nil || !exact || source == "" {
		return false
	}
	for _, item := range []struct{ id, url string }{{j.Binding.Source, j.task.Source.URL}, {source, url}} {
		n := j.sourcePolicies[item.id]
		r := asMap(n["rights"])
		if n["enabled"] != true || n["purpose"] != "news" || n["type"] != "rss" || requiresFacts(n) ||
			r["verified"] != true || r["allow_storage"] != true || !articleAllowed(n, item.url) {
			return false
		}
		b, err := ReadRegistry(ctx, j.Store.Control, j.task, item.id, n)
		if err != nil || b.Activation != j.Store.Binding.Activation || b.Plan != j.Store.Binding.Plan ||
			!reflect.DeepEqual(b.Config, j.Store.Binding.Config) {
			return false
		}
	}
	return true
}

func (j *PGJournal) resolveClusters(ctx context.Context) error {
	m := j.task.Source
	if j.state != "claimed" || j.index != 2 || j.inFlight != "" || !articleAllowed(j.Store.Native, m.URL) {
		return ErrScope
	}
	rows, err := j.Store.Hub.QueryContext(ctx, recentStories, float64(time.Now().UnixMicro())/1e6-float64(j.ingestDays)*86400)
	if err != nil {
		return err
	}
	defer rows.Close()
	type pair struct{ id, text string }
	var pairs []pair
	for rows.Next() {
		var p pair
		if err = rows.Scan(&p.id, &p.text); err != nil {
			return err
		}
		if textKey(p.text) == textKey(m.Text) {
			return ErrDuplicate
		}
		if needsCluster(m.Text, p.text) {
			pairs = append(pairs, p)
		}
	}
	if err = rows.Err(); err != nil {
		return err
	}
	j.distinct = map[string]string{}
	for _, p := range pairs {
		// A stored story has no second AI grant here. Keep ambiguous duplicates
		// on hold instead of passing another publisher's article to Qwen.
		if client, ok := j.cluster.(*OpenCode); ok && client.facts != nil {
			return ErrCluster
		}
		if j.cluster == nil {
			return ErrCluster
		}
		input := canon(obj{"candidate": p.text, "material": m.Text})
		digest := sha(input)
		path := filepath.Join(j.dir, "cluster-"+sha([]byte(p.id)))
		if err = j.guard(ctx, func() error {
			if !j.clusterAllowed(ctx, p.id, p.text) {
				return ErrCluster
			}
			return record(j.dir, filepath.Base(path)+".intent.json", obj{"claim_id": j.id, "story_id": p.id, "input_sha256": digest})
		}); err != nil {
			return err
		}
		var proof Completion
		raw, e := j.cluster.Generate(ctx, Writer, "cluster", input, &proof)
		if e != nil {
			return Unknown
		}
		replay, e := j.cluster.Replay(Writer, "cluster", input, proof)
		if e != nil || !bytes.Equal(raw, replay) || proof.Text != sha(raw) {
			return Unknown
		}
		if record(j.dir, filepath.Base(path)+".receipt.json", obj{"claim_id": j.id, "story_id": p.id, "input_sha256": digest, "native_completion": proof}) != nil {
			return Unknown
		}
		result := parseDoc(raw)
		same, ok := result["same_event"].(bool)
		if !ok || len(result) != 2 || strings.TrimSpace(str(result["reason"])) == "" {
			return ErrCluster
		}
		if same {
			return ErrDuplicate
		}
		j.distinct[p.id] = sha([]byte(p.text))
	}
	return nil
}
