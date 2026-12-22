package prepare

import (
	"context"
	"regexp"
	"slices"
	"unicode"
)

var signalURL = regexp.MustCompile("https?://[^\\s\\p{Z}]+")

func parserSignal(text string) string {
	score := 0
	for _, c := range signalURL.ReplaceAllString(text, "") {
		switch {
		case c >= 'а' && c <= 'я' || c >= 'А' && c <= 'Я' || c == 'ё' || c == 'Ё':
			score++
		case c <= unicode.MaxASCII && unicode.IsLetter(c):
			score--
		}
	}
	if score > 0 {
		return "ru"
	}
	return "en"
}

// BindCandidate fills one fresh journal from the authoritative observation.
// Hub external_id and material primary key are separate identities.
func (j *PGJournal) BindCandidate(ctx context.Context, t Task, d DigestEntry, exclusions string) (Task, error) {
	b, h := j.Store.Binding, j.Binding
	if j.id != "" || j.Evidence != "" || j.Revalidate != nil || j.Events == nil || j.Store.Now == nil || t.Instance != b.Instance || t.Revision != b.Revision || h.Source != d.Source || h.Material == "" || h.ExternalID == "" || !hash.MatchString(d.Observation) || t.Observation != "" && t.Observation != d.Observation {
		return Task{}, ErrScope
	}
	t.Observation = d.Observation
	read := func(ctx context.Context) (Material, string, error) {
		v, e := readSourceInput(ctx, j.Events, b, d, exclusions, j.id, j.Evidence, j.state)
		if e != nil {
			return Material{}, "", e
		}
		if v.Item.ID != h.ExternalID || !b.InScope(v.Item, j.Store.Now()) {
			return Material{}, "", ErrScope
		}
		v.Item.ID = h.Material
		v.Item.Language = parserSignal(v.Item.Title + " " + v.Item.Text)
		rights := asMap(b.SourceConfig["rights"])
		hashes := ids(rights["evidence_hashes"])
		slices.Sort(hashes)
		for k := range hashes {
			hashes[k] = "sha256:" + hashes[k]
		}
		proof := obj{"contract": "news-go-source-binding-v1", "instance_id": b.Instance, "profile_revision": b.Revision, "source_id": b.Source, "observation_id": d.Observation, "event_id": d.Event, "source_url": v.Item.URL, "external_id": h.ExternalID, "published_at": v.Item.Published, "poll_id": v.PollID, "poll_state_sha256": v.StateHash, "raw_sha256": v.RawHashes, "rights_hashes": hashes, "body_sha256": sha([]byte(v.Item.Text)), "title_sha256": sha([]byte(v.Item.Title)), "license_terms_sha256": rights["license_terms_sha256"], "license_terms_raw_sha256": v.TermsRaw, "requested_use": "summary", "parser_signal": v.Item.Language, "recheck": d.Recheck}
		return v.Item, sha(canon(proof)), nil
	}
	material, evidence, err := read(ctx)
	if err != nil {
		return Task{}, err
	}
	t.Source = material
	j.Evidence = evidence
	j.Revalidate = func(ctx context.Context, current Task, hub HubBinding) (string, error) {
		if current.Instance != b.Instance || current.Revision != b.Revision || current.Observation != d.Observation || hub != h {
			return "", Reconcile
		}
		fresh, sum, e := read(ctx)
		if e != nil {
			return "", e
		}
		if fresh != current.Source || sum != evidence {
			return "", Reconcile
		}
		return sum, nil
	}
	return t, nil
}
