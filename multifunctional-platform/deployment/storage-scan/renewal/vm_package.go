package renewal

import (
	"encoding/json"
	"strings"
)

func DryRequest(bound, guest []byte, preview bool) ([]byte, error) {
	b := decode(bound)
	if b["mode"] != "dry" || digest(guest) != captureGuestHash {
		return nil, invalidInputs
	}
	code := string(guest)
	if preview {
		const old = "'hold':guard()"
		if strings.Count(code, old) != 1 {
			return nil, invalidInputs
		}
		code = strings.Replace(code, old, "'hold':no_holds()", 1)
	}
	return canonical([]any{code, b}), nil
}

func CapturePackage(bound, engines, guest, dry []byte, modules map[string][]byte) (pkg, pending []byte, err error) {
	b, e, d := decode(bound), decode(engines), decode(dry)
	cp, _ := object(b["binding"])["checkpoint"].(string)
	rev := number(b["paused_activation_revision"])
	policy, _ := b["expected_live_policy_sha256"].(string)
	sources := document{}
	for k, v := range modules {
		sources[k] = document{"source": string(v), "sha256": digest(v)}
	}
	if digest(canonical(sources)) != restoreProfile.modules || digest(engines) != restoreProfile.engines || e == nil || digest(guest) != captureGuestHash || b["mode"] != "dry" || d == nil {
		return nil, nil, invalidInputs
	}
	b["mode"] = "capture"
	p := canonical(document{"checkpoint": cp, "guest": string(guest), "capture": b, "dry": d, "modules": sources, "restore_commit": b["source_commit"], "postgres": e["postgres"], "archive_uuid": d["archive_uuid"], "redis_image": e["redis_image"], "search_image": e["search_image"]})
	ev := canonical(document{"checkpoint": cp, "package_sha256": digest(p), "plan_sha256": b["independent_plan_sha256"], "activation_revision": rev, "capture_performed": false})
	if _, err := CaptureRequest(ev, p, rev, policy); err != nil {
		return nil, nil, err
	}
	return p, ev, nil
}

func RecordedDry(pkg []byte) ([]byte, int64, error) {
	p := decode(pkg)
	d := object(p["dry"])
	n := number(object(d["hold"])["polling_rev"])
	if n < 1 || d["capture_performed"] != false || d["writers"] != json.Number("7") {
		return nil, 0, invalidInputs
	}
	return canonical(d), n, nil
}
