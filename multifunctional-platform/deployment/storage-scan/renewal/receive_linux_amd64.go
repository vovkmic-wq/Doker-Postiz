package renewal

import (
	"bytes"
	"encoding/base64"
)

// MatchesCurrent is only for an idempotent reply after local verification.
func MatchesCurrent(raw []byte, current map[string][]byte) bool {
	f, e := decodeStage(raw)
	if e != nil || len(current) != len(f) {
		return false
	}
	for k, b := range f {
		if !bytes.Equal(b, current[k]) {
			return false
		}
	}
	return true
}

// decodeStage only validates the transport. Signature and archive checks
// remain mandatory before the candidate can be written or activated.
func decodeStage(raw []byte) (map[string][]byte, error) {
	if len(raw) == 0 || len(raw) > 65536 {
		return nil, badStage
	}
	wire, err := bridge(raw)
	if err != nil || len(wire) != len(stageNames) {
		return nil, badStage
	}
	files := make(map[string][]byte, len(stageNames))
	for _, name := range stageNames {
		text, _ := wire[name].(string)
		b, err := base64.StdEncoding.Strict().DecodeString(text)
		if err != nil || len(b) == 0 || len(b) > 32768 || base64.StdEncoding.EncodeToString(b) != text || decode(b) == nil {
			return nil, badStage
		}
		files[name] = b
	}
	return files, nil
}
