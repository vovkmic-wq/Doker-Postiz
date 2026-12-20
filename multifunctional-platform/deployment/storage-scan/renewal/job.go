package renewal

import (
	"bytes"
	"crypto/ed25519"
	"errors"
	"time"
)

// CheckJob verifies the immutable input set before reserving ledger slots.
// The archive, mandate and restoration still require independent validation.
func CheckJob(raw []byte, pin, head, archive string, floor int64, prior Transition, now time.Time, files map[string][]byte, key ed25519.PublicKey) error {
	bad := errors.New("RENEWAL_JOB_INVALID")
	j := decode(raw)
	hashes := object(j["approved_hashes"])
	issued := stamp(j["issued_at"])
	if len(raw) > 65536 || digest(raw) != pin || len(j) != 11 || j["schema"] != "news-omv-checkpoint-job-v1" || j["instance_id"] != instance || j["publication_authority"] != false ||
		len(head) != 64 || j["ledger_head"] != head || archive == "" || j["archive_uuid"] != archive || floor < 1 || floor >= 1<<62 || number(j["sequence_floor"]) != floor ||
		prior.RenewalSequence < 1 || len(prior.RenewalHash) != 64 || number(j["previous_renewal_sequence"]) != prior.RenewalSequence || j["previous_renewal_sha256"] != prior.RenewalHash ||
		issued.IsZero() || issued.After(now) || len(hashes) != 11 || len(files["renewal"]) > 65536 || decode(files["renewal"]) == nil || j["renewal_sha256"] != digest(files["renewal"]) {
		return bad
	}
	for _, name := range append(append([]string{}, required...), "request", "owner_lock") {
		data := files[name]
		if len(data) == 0 || len(data) > 16<<20 || hashes[name] != digest(data) {
			return bad
		}
	}
	cp, _ := decode(files["backup"])["checkpoint_id"].(string)
	if _, err := inspectCapture(files["capture"], files["roster"], cp, object(decode(files["policy"])["mandate"])); err != nil {
		return err
	}
	pins := map[string]string{}
	for _, name := range required {
		pins[name] = digest(files[name])
	}
	lock, request, err := GenerationInputs(pins, cp, head, floor, files["restore"], key)
	if err != nil || !bytes.Equal(lock, files["owner_lock"]) || !bytes.Equal(request, files["request"]) {
		return bad
	}
	_, err = Reservation(request, digest(request), key)
	return err
}
