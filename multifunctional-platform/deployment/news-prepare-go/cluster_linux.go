package prepare

import (
	"bytes"
	"context"
	_ "embed"
	"path/filepath"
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
		if j.cluster == nil {
			return ErrCluster
		}
		input := canon(obj{"candidate": p.text, "material": m.Text})
		digest := sha(input)
		path := filepath.Join(j.dir, "cluster-"+sha([]byte(p.id)))
		if err = j.guard(ctx, func() error {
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
