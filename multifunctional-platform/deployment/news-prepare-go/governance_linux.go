package prepare

import (
	"bytes"
	"context"
	"encoding/hex"
	"encoding/json"
	"path"
	"reflect"
	"regexp"
	"slices"
	"strings"
	"time"
)

// Read only signed, independently pinned policies prevalidated at rollout.
// Numbers are retained verbatim for signature and exact budget checks.
type obj = map[string]any

func asMap(a any) obj  { v, _ := a.(obj); return v }
func list(a any) []any { v, _ := a.([]any); return v }
func str(a any) string { v, _ := a.(string); return v }
func num(a any) int64 {
	n, ok := a.(json.Number)
	if !ok {
		return -1
	}
	v, e := n.Int64()
	if e != nil || v < 0 {
		return -1
	}
	return v
}
func parseDoc(b []byte) obj {
	if !uniqueJSON(b) {
		return nil
	}
	d := json.NewDecoder(bytes.NewReader(b))
	d.UseNumber()
	var r obj
	if d.Decode(&r) != nil {
		return nil
	}
	return r
}
func canon(v any) []byte {
	var b bytes.Buffer
	e := json.NewEncoder(&b)
	e.SetEscapeHTML(false)
	if e.Encode(v) != nil {
		return nil
	}
	return bytes.TrimSuffix(b.Bytes(), []byte("\n"))
}
func ids(v any) []string {
	var a []string
	for _, x := range list(v) {
		s := str(x)
		if s == "" || slices.Contains(a, s) {
			return nil
		}
		a = append(a, s)
	}
	return a
}

var storageID = regexp.MustCompile("^[A-Za-z0-9][A-Za-z0-9._:@/-]{0,127}$")

func scheduleOK(m obj, backup, restore int64) bool {
	interval := num(m["interval_seconds"])
	ttl := interval
	if value, exists := m["delegation_ttl_seconds"]; exists {
		ttl = num(value)
	}
	limit := min(backup, restore)
	return interval > 0 && interval < limit && interval <= ttl && ttl <= limit
}

func mandateOK(p obj) bool {
	key, e := hex.DecodeString(str(p["owner_public_key_hex"]))
	m := asMap(p["mandate"])
	rules := asMap(m["rules"])
	ap := asMap(p["approval"])
	ev := asMap(p["measurement_evidence"])
	if e != nil || len(p) != 19 || p["schema"] != "storage-policy-v4" || p["mode"] != "runtime" || p["synthetic_only"] != false || p["profile"] != "news" || p["instance_id"] != "news-ru-production-vm113" || p["continuity_mode"] != "verified_news_renewals" || !signed(canon(p), "vm113-news-ru-storage-policy", key) || !signed(canon(m), "news-storage-owner", key) || m["schema"] != "news-storage-mandate-v1" || m["instance_id"] != p["instance_id"] || rules["publication_authority"] != false || ap["bootstrap"] != nil || ap["approval_record_sha256"] != sha(canon(m)) || ap["window_exception"] != "vm113-news-ru-short-control-window-v1" || !hash.MatchString(str(m["verifier_sha256"])) || m["verifier_sha256"] == sha(key) || !hash.MatchString(str(rules["baseline_manifest_sha256"])) || len(ids(m["components"])) == 0 || len(ids(rules["expected_writers"])) == 0 || !slices.Equal(ids(p["allowed_operations"]), []string{"new_collection", "new_preparation", "new_send"}) {
		return false
	}
	if !scheduleOK(m, num(p["backup_max_age_seconds"]), num(p["restore_max_age_seconds"])) {
		return false
	}
	for _, k := range strings.Fields("instance_id profile allowed_operations volumes data_classes metric_max_age_seconds backup_max_age_seconds restore_max_age_seconds") {
		if p[k] == nil || !reflect.DeepEqual(rules[k], p[k]) {
			return false
		}
	}
	for _, k := range []string{"observer_image_digest", "observer_config_sha256"} {
		if str(ev[k]) == "" || rules[k] != ev[k] {
			return false
		}
	}
	return true
}
func volumeCheck(p, s obj) (bool, bool) {
	if len(s) != 8 || s["mounted"] != true || str(p["mount_path"]) == "" || p["mount_path"] != s["mount_path"] {
		return false, false
	}
	a, b := ids(p["consumers"]), ids(s["consumers"])
	slices.Sort(a)
	slices.Sort(b)
	if len(a) == 0 || !slices.Equal(a, b) {
		return false, false
	}
	warn := false
	for _, unit := range []string{"bytes", "inodes"} {
		free := num(s["free_"+unit])
		hard := num(p["hard_free_"+unit])
		soft := num(p["soft_free_"+unit])
		peak := num(p["measured_peak_"+unit])
		if free <= hard || hard < 0 || soft < hard || free > num(s["total_"+unit]) || peak < 0 {
			return false, false
		}
		// Subtract from free to avoid overflow of the reserve sum.
		left := free - peak/4
		if peak%4 != 0 {
			left--
		}
		for _, k := range []string{"wal_peak", "temporary_peak", "restore_reserve", "log_reserve", "backup_build_reserve"} {
			if unit == "inodes" && k == "wal_peak" {
				continue
			}
			v := num(p[k+"_"+unit])
			if v < 0 || left <= v {
				return false, false
			}
			left -= v
		}
		warn = warn || free <= soft
	}
	return true, warn
}
func validPG(dbs []any) bool {
	if len(dbs) == 0 || len(dbs) > 64 {
		return false
	}
	clusters := map[string]int64{}
	seen := map[[2]string]bool{}
	for _, v := range dbs {
		d := asMap(v)
		c, name := str(d["cluster_id"]), str(d["database"])
		key := [2]string{c, name}
		wal := num(d["wal_bytes"])
		rows := list(d["relations"])
		if len(d) != 7 || !storageID.MatchString(c) || !storageID.MatchString(name) || seen[key] || wal < 0 || num(d["database_bytes"]) < 0 || d["relation_size_method"] != "pg_total_relation_size" || d["relation_scope"] != "non_toast_user_tables" || rows == nil || len(rows) > 10000 {
			return false
		}
		if n, ok := clusters[c]; ok && n != wal {
			return false
		}
		clusters[c] = wal
		seen[key] = true
		names := map[string]bool{}
		for _, row := range rows {
			r := asMap(row)
			n := str(r["name"])
			if len(r) != 2 || n == "" || names[n] || num(r["total_bytes"]) < 0 {
				return false
			}
			names[n] = true
		}
	}
	return true
}

var requiredComponents = strings.Fields("backup_archive c05_media_raw docker postgres_database postgres_wal postiz search temporal temporary")

func validComponents(rows []any, mounts map[string]string) bool {
	if len(rows) > 64 {
		return false
	}
	seen := map[string]bool{}
	for _, v := range rows {
		c := asMap(v)
		id := str(c["component_id"])
		root := mounts[str(c["volume_id"])]
		f := str(c["path"])
		if len(c) != 6 || !storageID.MatchString(id) || seen[id] || root == "" || !path.IsAbs(f) || path.Clean(f) != f || f != root && !strings.HasPrefix(f, strings.TrimSuffix(root, "/")+"/") || c["state"] != "measured" || num(c["bytes"]) < 0 || num(c["inodes"]) < 0 {
			return false
		}
		seen[id] = true
	}
	for _, k := range requiredComponents {
		if !seen[k] {
			return false
		}
	}
	return true
}
func checkMetrics(p, m obj, now time.Time) (bool, bool) {
	sv := asMap(m["critical_services"])
	if len(m) != 10 || len(sv) != 4 || m["schema"] != "storage-snapshot-v1" || m["profile"] != "news" || m["instance_id"] != p["instance_id"] || !validPG(list(m["postgres"])) {
		return false, false
	}
	for _, k := range strings.Fields("editorial_db job_api artifact_store durable_attempt_journal") {
		if sv[k] != "ready" {
			return false, false
		}
	}
	conf := map[string]obj{}
	mounts := map[string]string{}
	for _, v := range list(p["volumes"]) {
		row := asMap(v)
		id := str(row["volume_id"])
		if !storageID.MatchString(id) || conf[id] != nil {
			return false, false
		}
		conf[id] = row
		mounts[id] = str(row["mount_path"])
	}
	if len(conf) == 0 || !validComponents(list(m["components"]), mounts) {
		return false, false
	}
	warn := false
	for _, v := range list(m["volumes"]) {
		row := asMap(v)
		id := str(row["volume_id"])
		ok, w := volumeCheck(conf[id], row)
		if !ok {
			return false, false
		}
		delete(conf, id)
		warn = warn || w
	}
	classes := asMap(m["data_class_bytes"])
	if len(conf) > 0 || len(classes) == 0 || len(classes) != len(list(p["data_classes"])) {
		return false, false
	}
	seen := map[string]bool{}
	for _, v := range list(p["data_classes"]) {
		c := asMap(v)
		id := str(c["class_id"])
		n := num(classes[id])
		if seen[id] || n < 0 || n > num(c["max_hot_bytes"]) {
			return false, false
		}
		seen[id] = true
	}
	b := asMap(m["backup_restore"])
	if len(b) != 3 {
		return false, false
	}
	warn = warn || b["last_restore_test_state"] != "passed"
	for k, limit := range map[string]string{"last_verified_backup_at": "backup_max_age_seconds", "last_restore_test_at": "restore_max_age_seconds"} {
		at, e := time.Parse(time.RFC3339Nano, str(b[k]))
		if e != nil || at.After(now) {
			return false, false
		}
		warn = warn || now.Sub(at).Seconds() > float64(num(p[limit]))
	}
	return true, warn
}
func evaluateV4(ctx context.Context, t Task, pb, sb []byte) (json.RawMessage, error) {
	return evaluateAt(ctx, t, pb, sb, time.Now())
}
func evaluateAt(ctx context.Context, t Task, pb, sb []byte, now time.Time) (json.RawMessage, error) {
	p, s := policyDocument(pb), parseDoc(sb)
	if ctx.Err() != nil || !mandateOK(p) || !storageID.MatchString(str(p["policy_id"])) || num(p["revision"]) <= 0 || p["instance_id"] != t.Instance || len(s) != 11 || s["schema"] != "storage-snapshot-v2" || !storageID.MatchString(str(s["snapshot_id"])) || s["policy_revision"] != p["revision"] || s["policy_id"] != p["policy_id"] || s["profile"] != "news" || s["instance_id"] != t.Instance {
		return nil, ErrAdmission
	}
	ev, c, coverage, m := asMap(p["measurement_evidence"]), asMap(s["collector"]), asMap(s["coverage"]), asMap(s["metrics"])
	at, e := time.Parse(time.RFC3339Nano, str(s["observed_at"]))
	if e != nil || at.After(now) || now.Sub(at).Seconds() >= float64(num(p["metric_max_age_seconds"])) || m["observed_at"] != s["observed_at"] || len(c) != 4 || len(coverage) != 4 || coverage["complete"] != true || !slices.Equal(ids(coverage["expected_components"]), requiredComponents) || !reflect.DeepEqual(coverage["missing_components"], []any{}) || !reflect.DeepEqual(coverage["unavailable_metrics"], []any{}) {
		return nil, ErrAdmission
	}
	for k, tag := range map[string]string{"observer_id": "observer_id", "observer_version": "observer_version", "image_digest": "observer_image_digest", "config_sha256": "observer_config_sha256"} {
		if str(ev[tag]) == "" || c[k] != ev[tag] {
			return nil, ErrAdmission
		}
	}
	ok, warn := checkMetrics(p, m, now)
	if !ok {
		return nil, ErrAdmission
	}
	state, code := "allowed", "STORAGE_ADMISSION_ALLOWED"
	if warn {
		state, code = "warning", "STORAGE_ADMISSION_WARNING"
	}
	return json.Marshal(obj{"allowed": true, "state": state, "reason_code": code, "operation": "new_preparation", "profile": "news", "instance_id": t.Instance, "ready_sha256": t.Admission, "policy_id": p["policy_id"], "policy_revision": p["revision"], "policy_sha256": sha(pb), "snapshot_sha256": sha(sb)})
}
