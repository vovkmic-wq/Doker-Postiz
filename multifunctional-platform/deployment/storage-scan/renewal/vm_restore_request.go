package renewal

import "errors"

type restorePins struct{ engines, modules string }

var restoreProfile = restorePins{
	engines: "daf942e8d28379cb9f3e7fc9a8aef951085c82bc27736c47057db7c6ce69dffc",
	modules: "487c6eb9570e917d958ff0cb6bcf4fdaa6ae6e9555ecdb973183e2ebf27737d1",
}
var badRestoreRequest = errors.New("VM_RESTORE_INPUT_INVALID")

// RestoreRequest reconstructs exactly the isolated restore input. Never trust
// the package's own checksums as authority for executable modules or images.
func (v VMInput) RestoreRequest(uuid string) ([]byte, error) {
	if e := v.CheckRecordedCapture(); e != nil {
		return nil, e
	}
	return restorePayload(decode(v.Package), decode(v.Result), digest(v.Capture), uuid, restoreProfile)
}

func restorePayload(p, result document, captureHash, uuid string, pins restorePins) ([]byte, error) {
	cp, _ := p["checkpoint"].(string)
	a := object(p["capture"])
	plan := object(a["plan"])
	engines := document{"postgres": p["postgres"], "redis_image": p["redis_image"], "search_image": p["search_image"]}
	if !checkpointName.MatchString(cp) || plan["archive_directory"] != "/srv/news-ru-checkpoint-archive/"+cp ||
		plan["instance_id"] != instance || uuid == "" || p["archive_uuid"] != uuid || object(p["dry"])["archive_uuid"] != uuid ||
		digest(canonical(engines)) != pins.engines || digest(canonical(p["modules"])) != pins.modules ||
		result["plan_sha"] != digest(canonical(plan)) || result["capture_sha256"] != captureHash ||
		result["outcome"] != "captured" || result["capture_state"] != "captured_unsigned" ||
		number(result["writers"]) != 7 || number(result["components"]) != 14 || number(result["quiescence_checks"]) != 28 {
		return nil, badRestoreRequest
	}
	if _, e := vmRoster(list(a["independent_writer_roster"]), object(result["writer_readback"])); e != nil {
		return nil, e
	}
	return canonical(document{"archive": plan["archive_directory"], "archive_uuid": uuid, "capture_sha256": captureHash, "instance_id": instance,
		"modules": p["modules"], "postgres": p["postgres"], "redis_image": p["redis_image"], "search_image": p["search_image"]}), nil
}
