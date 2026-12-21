package prepare

import (
	"reflect"
	"slices"
	"strconv"
	"strings"
)

// Preserve the original links in the prompt. A proposed primary ID is
// accepted only if the writer independently returns the full expected map.
func numericReference(m Material, a Raw) (obj, int, Raw) {
	parts, err := numberedSource(m.Text, false)
	if err != nil {
		return nil, -1, a
	}
	b, _ := positionalLinks(a, true)
	b.Segments = slices.Clone(b.Segments)
	b.Links = slices.Clone(b.Links)
	original := slices.Clone(b.Links)
	changed := -1
	for i, s := range b.Segments {
		refs, e := linkedParts(b, parts, i)
		if e != nil {
			return nil, -1, a
		}
		if len(refs) != 1 || factNumbers(s.Text, refs[0].Quote) {
			continue
		}
		if changed >= 0 {
			return nil, -1, a
		}
		id := 0
		for k, q := range parts {
			q = strings.TrimSpace(q)
			if !v3Equivalent(s.Text, q) {
				continue
			}
			if id != 0 || strings.Count(m.Text, q) != 1 {
				return nil, -1, a
			}
			id, _ = strconv.Atoi(k)
		}
		if id == 0 || id == s.EvidenceID {
			return nil, -1, a
		}
		b.Segments[i].EvidenceID = id
		b.Links[i] = []int{id}
		changed = i
	}
	if changed < 0 {
		return nil, -1, a
	}
	if _, err := projectCurrent(m, b, true); err != nil {
		return nil, -1, a
	}
	return obj{"failure": linkConflict, "fragments": parts, "segments": b.Segments, "evidence_ids": original, "previous_sha256": sha(canon(a)), "confirm_numeric_link": true}, changed, b
}

func confirmNumericLink(m Material, b Raw, raw []byte) (Raw, bool) {
	var reply struct {
		Links [][]int `json:"evidence_ids"`
	}
	if !strictObject(raw, &reply) || !reflect.DeepEqual(reply.Links, b.Links) {
		return Raw{}, false
	}
	_, err := projectCurrent(m, b, true)
	return b, err == nil
}
