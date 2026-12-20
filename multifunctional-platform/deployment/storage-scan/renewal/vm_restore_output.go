package renewal

import (
	"bytes"
	"encoding/json"
	"errors"
	"io"
	"unicode/utf8"
)

// ParseRestoreOutput accepts Python's noncanonical outer object while preserving
// exact receipt bytes for digest verification. No partial result on failure.
func ParseRestoreOutput(raw, policy []byte, checkpoint string) (backup, restore []byte, err error) {
	bad := errors.New("RENEWAL_VM_RESTORE_OUTPUT_INVALID")
	if len(raw) > 5<<20 || !utf8.Valid(raw) {
		return nil, nil, bad
	}
	d := json.NewDecoder(bytes.NewReader(raw))
	d.UseNumber()
	if token, e := d.Token(); e != nil || token != json.Delim('{') {
		return nil, nil, bad
	}
	fields := document{}
	for d.More() {
		key, e := d.Token()
		name, ok := key.(string)
		if e != nil || !ok {
			return nil, nil, bad
		}
		if _, dup := fields[name]; dup {
			return nil, nil, bad
		}
		value, e := d.Token()
		if e != nil {
			return nil, nil, bad
		}
		switch name {
		case "components":
			if value != json.Number("14") {
				return nil, nil, bad
			}
		case "scope":
			if value != "isolated_no_sender" {
				return nil, nil, bad
			}
		case "backup", "restore":
			if _, ok := value.(string); !ok {
				return nil, nil, bad
			}
		default:
			return nil, nil, bad
		}
		fields[name] = value
	}
	if token, e := d.Token(); e != nil || token != json.Delim('}') || len(fields) != 4 {
		return nil, nil, bad
	}
	if _, e := d.Token(); e != io.EOF {
		return nil, nil, bad
	}
	backup = []byte(fields["backup"].(string))
	restore = []byte(fields["restore"].(string))
	if e := VerifyVMRecovery(backup, restore, policy); e != nil {
		return nil, nil, e
	}
	receipt := decode(backup)
	if receipt["checkpoint_id"] != checkpoint || len(list(receipt["components"])) != 14 {
		return nil, nil, bad
	}
	return backup, restore, nil
}
