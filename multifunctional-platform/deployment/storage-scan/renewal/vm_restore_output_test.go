package renewal

import (
	"bytes"
	"fmt"
	"strings"
	"testing"
)

func restoreOutputFixture(count int) (string, []byte, []byte, []byte) {
	var names []string
	var rows, results []document
	for i := 0; i < count; i++ {
		name := fmt.Sprintf("db-%02d", i)
		names = append(names, name)
		pin := digest([]byte(name))
		rows = append(rows, document{"component_id": name, "artifact": name + ".dump", "byte_length": 12, "sha256": digest(nil), "source_fingerprint_sha256": pin})
		results = append(results, document{"component_id": name, "restored_fingerprint_sha256": pin})
	}
	policy := canonical(document{"schema": "storage-policy-v4", "instance_id": instance, "profile": "news", "mandate": document{"components": names}})
	backup := canonical(document{"schema": "storage-backup-receipt-v1", "instance_id": instance, "profile": "news", "checkpoint_id": "cp-1", "verified_at": "2020-01-01T00:00:00Z", "state": "verified", "components": rows})
	restore := canonical(document{"schema": "storage-restore-receipt-v1", "instance_id": instance, "profile": "news", "checkpoint_id": "cp-1", "verified_at": "2020-01-01T00:00:01Z", "state": "passed", "isolated": true, "paused": true, "components": results, "backup_receipt_sha256": digest(backup)})
	raw := fmt.Sprintf(`{"backup": %q, "restore": %q, "scope": "isolated_no_sender", "components": 14}`, backup, restore)
	return raw, policy, backup, restore
}

func TestParseRestoreOutput(t *testing.T) {
	raw, p, a, z := restoreOutputFixture(14)
	gotA, gotZ, err := ParseRestoreOutput([]byte(raw+"\n"), p, "cp-1")
	if err != nil || !bytes.Equal(gotA, a) || !bytes.Equal(gotZ, z) {
		t.Fatal(err)
	}
	reject := func(s string, policy []byte, cp string) {
		t.Helper()
		if aa, zz, e := ParseRestoreOutput([]byte(s), policy, cp); e == nil || aa != nil || zz != nil {
			t.Fatal("accepted invalid restore output")
		}
	}
	reject(raw, p, "cp-2")
	reject(raw, nil, "cp-1")
	for _, n := range []int{13, 15} {
		s, pol, aa, zz := restoreOutputFixture(n)
		if e := VerifyVMRecovery(aa, zz, pol); e != nil {
			t.Fatal(e)
		}
		reject(s, pol, "cp-1")
	}
	for name, s := range map[string]string{
		"truncated": raw[:len(raw)-1], "partial": raw[:200], "empty": "", "extra": raw + "{}", "garbage": raw + "x",
		"unknown": `{"x":0,` + raw[1:], "duplicate": `{"components":14,` + raw[1:], "escaped_dup": `{"scop\u0065":"isolated_no_sender",` + raw[1:],
		"missing": strings.Replace(raw, `, "components": 14`, "", 1), "scope": strings.Replace(raw, "isolated_no_sender", "other", 1),
		"nested":       strings.Replace(raw, `"components": 14`, `"components": [14]`, 1),
		"float":        strings.Replace(raw, `"components": 14`, `"components": 14.0`, 1),
		"string":       strings.Replace(raw, `"components": 14`, `"components": "14"`, 1),
		"noncanonical": strings.Replace(raw, `"restore": "{`, `"restore": " {`, 1),
		"tampered":     strings.Replace(raw, "passed", "failed", 1),
	} {
		t.Run(name, func(t *testing.T) { reject(s, p, "cp-1") })
	}
}
