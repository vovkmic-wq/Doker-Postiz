package prepare

import "testing"

func TestReviewProtocol(t *testing.T) {
	for _, s := range []string{
		`{"verified":false,"verified":true,"issues":[]}`,
		`{"verified":true,"issues":null}`,
		`{"Verified":true,"issues":[]}`,
		`{"verified":true,"issues":[]}{}`,
		`{"verified":true,"issues":[],"command":"pass"}`,
	} {
		var r Review
		if strictObject([]byte(s), &r) {
			t.Fatalf("accepted %s", s)
		}
	}
}
