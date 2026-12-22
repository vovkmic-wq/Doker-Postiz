package renewal

import (
	"bytes"
	"errors"
)

type VMInput struct {
	Previous                                                                     string
	Sequence                                                                     int64
	Verified, Pending, Report, Package, Result, Backup, Restore, Capture, Policy []byte
}

var invalidInputs = errors.New("NEWS_CHECKPOINT_INPUT_INVALID")

func (v VMInput) Checkpoint() (string, error) {
	report, plan := decode(v.Report), decode(v.Verified)
	cp, _ := plan["checkpoint"].(string)
	if !shaPattern.MatchString(v.Previous) || v.Sequence < 12 || !bytes.Equal(v.Pending, v.Verified) || len(v.Report) > 2048 || !checkpointName.MatchString(cp) || report["checkpoint"] != cp || report["previous"] != v.Previous || number(report["sequence"]) != v.Sequence || report["state"] != "verified" || number(report["components"]) != 14 {
		return "", invalidInputs
	}
	return cp, nil
}

// Documents derives the OMV inputs from the local capture and isolated restore.
// Caller checks the current signed policy and actual archive before persistence.
func (v VMInput) Documents() (map[string][]byte, error) {
	cp, e := v.Checkpoint()
	if e != nil {
		return nil, e
	}
	plan, report, result := decode(v.Verified), decode(v.Report), decode(v.Result)
	in := object(decode(v.Package)["capture"])
	capturePlan := canonical(in["plan"])
	commit, _ := in["source_commit"].(string)
	if plan["package_sha256"] != digest(v.Package) || plan["plan_sha256"] != digest(capturePlan) || result["plan_sha"] != digest(capturePlan) || in["independent_plan_sha256"] != digest(capturePlan) || len(object(in["plan"])) == 0 ||
		number(object(in["binding"])["vmid"]) != 113 || commit != "fcfff9d441210642de4db0cf485ba1c35819b21f" ||
		result["outcome"] != "captured" || number(result["quiescence_checks"]) != 28 || number(result["writers"]) != 7 || number(result["components"]) != 14 || result["capture_sha256"] != digest(v.Capture) {
		return nil, invalidInputs
	}
	m := object(decode(v.Policy)["mandate"])
	b, r := decode(v.Backup), decode(v.Restore)
	if b["instance_id"] != instance || r["instance_id"] != instance || b["checkpoint_id"] != cp || r["checkpoint_id"] != cp || b["state"] != "verified" || r["state"] != "passed" || r["isolated"] != true || r["paused"] != true || r["backup_receipt_sha256"] != digest(v.Backup) || len(list(b["components"])) != 14 || stamp(r["verified_at"]).IsZero() {
		return nil, invalidInputs
	}
	if _, e := components(list(m["components"]), list(b["components"]), list(r["components"])); e != nil {
		return nil, e
	}
	writers := object(result["writer_readback"])
	roster, e := vmRoster(list(in["independent_writer_roster"]), writers)
	if e != nil {
		return nil, e
	}
	if _, e = inspectCapture(v.Capture, roster, cp, m); e != nil {
		return nil, e
	}
	docs := map[string][]byte{"backup": v.Backup, "restore": v.Restore, "capture": v.Capture, "policy": v.Policy, "roster": roster, "capture_plan": capturePlan,
		"deployment":       canonical(document{"commit": commit, "writers": decode(v.Capture)["writer_roster"], "vmid": 113}),
		"source_runtime":   canonical(document{"binding": in["binding"], "writers": writers}),
		"restored_runtime": canonical(document{"scope": "isolated_no_sender", "proof": report, "verified_at": r["verified_at"], "components": r["components"]})}
	payload := map[string][]byte{}
	hashes := map[string]string{}
	for k, raw := range docs {
		if (k == "backup" || k == "restore" || k == "capture") && report[k] != digest(raw) {
			return nil, invalidInputs
		}
		hashes[k] = digest(raw)
		payload[k+".json"] = raw
	}
	payload["manifest.json"] = canonical(hashes)
	return payload, nil
}
