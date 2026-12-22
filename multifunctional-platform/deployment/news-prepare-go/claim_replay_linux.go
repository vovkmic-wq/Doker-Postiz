package prepare

import (
	"context"
	"database/sql"
	"encoding/json"
	"os"
	"path/filepath"
	"reflect"
	"strings"
	"syscall"
)

// NativeReplay reconstructs the exact requests without creating model sessions.
// The caller supplies authoritative task and Hub data, never a prompt from disk.
func NativeReplay(root, id string, client *OpenCode, t Task, selective bool, binding RegistryBinding, native obj) Replay {
	return func(ctx context.Context, tx *sql.Tx, d DraftCommit) error {
		var row []byte
		if tx == nil || t.Source != d.Material || t.Source.ID != d.Binding.Material ||
			binding.Source != d.Binding.Source || !replayPolicy(client, t.Source, selective, binding, native) {
			return Reconcile
		}
		if err := tx.QueryRowContext(ctx, "SELECT row_to_json(m) FROM public.materials m WHERE id=$1 AND story_id=$2 AND source_id=$3", d.Binding.Material, d.Binding.Story, d.Binding.Source).Scan(&row); err != nil {
			return err
		}
		return replayClaim(ctx, root, id, client, t, parseDoc(row), d, selective)
	}
}
func replayPolicy(client *OpenCode, m Material, selective bool, b RegistryBinding, n obj) bool {
	if client == nil || n["id"] != b.Source || !channelBinding(n, b.SourceConfig) {
		return false
	}
	if !requiresFacts(n) {
		return client.facts == nil
	}
	expected := factsForReading(m)
	if !factPermission(b, n) || !selective || !client.linked || !client.v3 {
		return false
	}
	if client.facts == nil {
		// A failed strict fact extraction falls back to linked-v3, never to
		// unverified generation. Recompute the decision from the source so a
		// replay cannot drop a fact projection that was actually available.
		return expected == nil
	}
	return expected != nil && client.facts.validFor(m) && reflect.DeepEqual(client.facts, expected)
}
func replayClaim(ctx context.Context, root, id string, client *OpenCode, t Task, material obj, d DraftCommit, selective bool) error {
	if !journalID.MatchString(id) || client == nil || !filepath.IsAbs(root) || material == nil || d.Material != t.Source {
		return Reconcile
	}
	path := filepath.Join(root, id)
	if real, e := filepath.EvalSymlinks(path); e != nil || real != path {
		return Reconcile
	}
	fd, e := syscall.Open(path, syscall.O_CLOEXEC|syscall.O_RDONLY|syscall.O_NOFOLLOW|syscall.O_DIRECTORY, 0)
	if e != nil {
		return Reconcile
	}
	dir := os.NewFile(uintptr(fd), path)
	defer dir.Close()
	info, e := dir.Stat()
	if e != nil || info.Mode().Perm()&0077 != 0 {
		return Reconcile
	}
	names, e := dir.Readdirnames(-1)
	if e != nil {
		return Reconcile
	}
	present := map[string]bool{}
	for _, name := range names {
		present[name] = true
	}
	m := t.Source
	if client.facts != nil && (!client.facts.validFor(m) || !client.facts.supports(d.Draft) || normal(d.Draft.Title) == normal(m.Title)) {
		return Reconcile
	}
	projected, err := replayProjection(m, d.Answer, client.v3)
	if err != nil || !reflect.DeepEqual(projected, d.Draft) {
		return Reconcile
	}
	route := ReviewRoute{}
	if selective {
		route = replayRoute(m, d.Draft, present["repair.intent.json"] || present["repair.receipt.json"], client.v3, d.Route)
	}
	if d.Route.Mode == "manual" && route.Mode == "required" {
		if len(d.Checks) != 1 || d.Checks[0] != "EDITOR_REVIEW_REQUIRED" {
			return Reconcile
		}
		route.Mode = "manual"
	}
	if d.Route != route || (route.Mode == "skipped" || route.Mode == "manual") && (d.Review.Verified || d.Review.Issues != nil) {
		return Reconcile
	}
	parts, e := Numbered(m.Text)
	if e != nil {
		return Reconcile
	}
	inputs := obj{"language": obj{"expected_language": "ru", "parser_signal": m.Language, "title": m.Title, "text": m.Text}, "classify": obj{"channel": t.Channel, "materials": []obj{material}}, "draft": draftContext(m, parts, t.Channel)}
	if !selective {
		inputs["language_review"] = inputs["language"]
	}
	if route.Mode != "skipped" && route.Mode != "manual" {
		inputs["verify"] = reviewContext(m, d.Draft)
	}
	steps := operations
	repair := present["repair.intent.json"] || present["repair.receipt.json"]
	var original Raw
	var numericConfirmation bool
	batch := true
	if repair {
		if (route.Mode == "skipped" && !client.v3) || !client.numericEvidence {
			return Reconcile
		}
		steps = []string{"language", "language_review", "classify", "draft", "repair", "verify"}
	}
	for _, op := range steps {
		if ctx.Err() != nil {
			return ctx.Err()
		}
		input, ok := inputs[op]
		if !ok {
			if present[op+".intent.json"] || present[op+".receipt.json"] {
				return Reconcile
			}
			continue
		}
		data, e := json.Marshal(input)
		if e != nil {
			return Reconcile
		}
		intent, e := readJournal(dir, op+".intent.json")
		// Only select the representation matching the durable intent, including
		// pre-regional V3 prompts with the old budget for short inputs.
		if e == nil && (op == "classify" || op == "draft") && selective && client.v3 {
			candidates := []obj{{"channel": regionalChannel(t.Channel), "materials": []obj{material}}}
			if op == "draft" {
				candidates = []obj{selectiveDraftContext(m, parts, t.Channel)}
				if candidates[0]["evidence_format"] == adjacentHint {
					candidates = append(candidates, priorAdjacentContext(m, parts, t.Channel))
				}
				for _, hint := range []string{selectiveEvidenceFormat, previousFocusedFormat, legacySelectiveEvidenceFormat} {
					prior := draftContext(m, parts, t.Channel)
					prior["news_ru_draft_budget"].(map[string]int)["max_segments"] = 3
					prior["evidence_format"] = hint
					candidates = append(candidates, prior)
				}
			}
			if t.Channel["geography"] != nil {
				previous := obj{"channel": regionalChannel(t.Channel), "materials": []obj{material}}
				if op == "draft" {
					previous = priorAdjacentContext(m, parts, t.Channel)
				}
				previous["channel"].(obj)["regional_scope"] = strings.TrimSpace(priorRegionalScope)
				candidates = append(candidates, previous)
			}
			for _, candidate := range candidates {
				current, err := json.Marshal(candidate)
				if err == nil && parseDoc(intent)["input_sha256"] == sha(current) {
					data = current
					break
				}
			}
		}
		if e != nil || !reflect.DeepEqual(parseDoc(intent), obj{"claim_id": id, "operation": op, "input_sha256": sha(data)}) {
			return Reconcile
		}
		receipt, e := readJournal(dir, op+".receipt.json")
		if e != nil {
			return Reconcile
		}
		r := parseDoc(receipt)
		if len(r) != 4 || r["claim_id"] != id || r["operation"] != op || r["input_sha256"] != sha(data) {
			return Reconcile
		}
		var proof Completion
		if !strictObject(canon(r["native_completion"]), &proof) {
			return Reconcile
		}
		model := Writer
		if op == "language_review" || op == "verify" {
			model = Reviewer
		}
		raw, e := client.Replay(model, op, data, proof)
		if e != nil {
			return Reconcile
		}
		switch op {
		case "language", "language_review":
			if !diagnosticValid(raw) {
				return Reconcile
			}
		case "classify":
			var verdict struct {
				Relevance float64 `json:"relevance"`
				Decision  string  `json:"decision"`
				Reason    string  `json:"reason"`
			}
			q, ok := asMap(t.Channel["quality"])["min_relevance"].(float64)
			if !ok || !(q >= 0 && q <= 1) || !strictObject(raw, &verdict) || verdict.Decision != "accept" || verdict.Relevance < q || verdict.Relevance > 1 || strings.TrimSpace(verdict.Reason) == "" {
				return Reconcile
			}
		case "draft":
			var a Raw
			if !strictObject(raw, &a) {
				return Reconcile
			}
			if repair {
				v, i, aligned := currentRepair(m, a, client.v3)
				if client.v3 {
					intent, err := readJournal(dir, "repair.intent.json")
					if err != nil {
						return Reconcile
					}
					want := parseDoc(intent)["input_sha256"]
					matches := func() bool {
						encoded, err := json.Marshal(v)
						return err == nil && want == sha(encoded)
					}
					if !matches() {
						aligned = a
						v, i = versionedRepairPlan(m, a, true, true)
					}
					if !matches() && v["failure"] == groupCopied {
						batch = false
						v, i = versionedRepairPlan(m, a, true, false)
					}
					if !matches() {
						return Reconcile
					}
				}
				if i < 0 {
					return Reconcile
				}
				inputs["repair"] = v
				numericConfirmation = v["confirm_numeric_link"] == true
				original = aligned
			} else if !reflect.DeepEqual(a, d.Answer) {
				return Reconcile
			}
		case "repair":
			var a Raw
			var ok bool
			if numericConfirmation {
				a, ok = confirmNumericLink(m, original, raw)
			} else {
				a, ok = versionedRepairResult(m, original, raw, client.v3, batch)
			}
			if !ok || !reflect.DeepEqual(a, d.Answer) {
				return Reconcile
			}
		case "verify":
			var v Review
			if !strictObject(raw, &v) || !reflect.DeepEqual(v, d.Review) {
				return Reconcile
			}
		}
	}
	return nil
}
