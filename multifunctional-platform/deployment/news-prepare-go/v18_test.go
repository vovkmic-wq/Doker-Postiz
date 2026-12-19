package prepare

import (
	"encoding/json"
	"os"
	"reflect"
	"testing"
	"time"
)

func TestV18PythonReview(t *testing.T) {
	b, err := os.ReadFile("python-v18.json")
	if err != nil {
		t.Fatal(err)
	}
	var v struct {
		Source Material
		Raw    Raw
		Draft  Draft
		Verify map[string]any
	}
	if err = json.Unmarshal(b, &v); err != nil {
		t.Fatal(err)
	}
	v.Source.Published = time.Unix(1796144744, 0)
	d, err := Project(v.Source, v.Raw)
	if err != nil || !reflect.DeepEqual(d, v.Draft) {
		t.Fatalf("projection mismatch: %v", err)
	}
	got, err := json.Marshal(reviewContext(v.Source, d))
	want, _ := json.Marshal(v.Verify)
	if err != nil || string(got) != string(want) {
		t.Fatal("V18 review input differs from Python")
	}
}
