package renewal

import (
	"errors"
	"testing"
)

func TestInterruptedStageNeverResends(t *testing.T) {
	dir := t.TempDir()
	s := Staging{[]byte("body"), digest([]byte("pins")), 21}
	calls := 0
	for i := 0; i < 2; i++ {
		_, err := s.deliver(dir, func([]byte) ([]byte, error) { calls++; return nil, errors.New("response lost") })
		if err != ErrStageUnknown || calls != 1 {
			t.Fatal(err, calls)
		}
	}
}
func TestStageReply(t *testing.T) {
	s := Staging{[]byte("payload"), digest([]byte("pins")), 20}
	for _, state := range []string{"staged", "already_present", "timeout", "wrong", "unknown", "malformed"} {
		calls := 0
		got, err := s.Send(func(payload []byte) ([]byte, error) {
			calls++
			if string(payload) != "payload" {
				t.Fatal("payload")
			}
			switch state {
			case "timeout":
				return nil, errors.New("timeout")
			case "malformed":
				return []byte("{"), nil
			case "wrong":
				return canonical(document{"state": "staged", "digest": digest(nil)}), nil
			}
			return canonical(document{"state": state, "digest": s.digest}), nil
		})
		if calls != 1 {
			t.Fatal("multiple sends")
		}
		if state == "staged" || state == "already_present" {
			if err != nil || got != state {
				t.Fatal(err)
			}
		} else if err != ErrStageUnknown {
			t.Fatal(state, err)
		}
	}
}
