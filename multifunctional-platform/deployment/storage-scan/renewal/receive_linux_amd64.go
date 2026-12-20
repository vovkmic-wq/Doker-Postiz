package renewal

import "encoding/base64"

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
