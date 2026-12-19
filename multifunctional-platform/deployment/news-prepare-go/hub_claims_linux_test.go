package prepare

import (
	"reflect"
	"testing"
)

func TestExactHubEvidence(t *testing.T) {
	m := Material{ID: "source", Text: "Первый факт. Вставка. Второй факт."}
	d := Draft{Body: "Связанные сведения.", Claims: []Claim{{"Связанные сведения.", "Первый факт.\nВторой факт.", "source"}}, Support: [][]Support{{{1, "Первый факт."}, {3, "Второй факт."}}}}
	original := string(canon(d))
	claims, err := hubClaims(m, d)
	if err != nil || len(claims) != 2 || claims[0].Quote != "Первый факт." || claims[1].Quote != "Второй факт." || claims[1].Text != d.Body || string(canon(d)) != original {
		t.Fatal("hub evidence", claims, err)
	}
	d.Support[0][1].ID = 2
	if _, err := hubClaims(m, d); err == nil {
		t.Fatal("substituted fragment")
	}
	d.Support = nil
	if legacy, err := hubClaims(m, d); err != nil || !reflect.DeepEqual(legacy, d.Claims) {
		t.Fatal("legacy")
	}
}
