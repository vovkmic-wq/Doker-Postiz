package prepare

import (
	"testing"
	"time"
)

func TestPlannedWorkDoesNotProveSequence(t *testing.T) {
	m := Material{Text: "Теперь на его месте планируют построить съезды и развязку Большого Смоленского моста через Неву."}
	d := Draft{Body: "Строительство развязки Большого Смоленского моста через Неву начнут после сноса здания."}
	if !unsupportedSequence(m, d) {
		t.Fatal("invented sequence")
	}
	if unsupportedSequence(m, Draft{Body: "На участке планируют построить развязку."}) {
		t.Fatal("plan")
	}
	m.Text += " Строительство начнут после сноса здания."
	if unsupportedSequence(m, d) {
		t.Fatal("explicit sequence")
	}
}

func TestExactOneSentenceRepair(t *testing.T) {
	if !validRepairPrompt() {
		t.Fatal("pin")
	}
	m := Material{ID: "test", URL: "https://example.org/a", Published: time.Unix(1, 0), Text: "В городе могут ввести новый тариф. Для последующего введения тарифа общественный транспорт оснащают валидаторами."}
	a := Raw{Title: "В городе предложили новый тариф", Decision: "accept", Confidence: 1, Reasons: []string{}, Payload: map[string]int{}, Segments: []Segment{{"В городе рассматривают новый тариф.", 1}, {"Для последующего введения тарифа общественный транспорт оснащают валидаторами.", 2}}}
	if _, i := repairInput(m, a); i != 1 {
		t.Fatal("missing copy")
	}
	changed, ok := applyRepair(m, a, []byte(`{"text":"Для запуска тарифа в транспорте устанавливают валидаторы."}`))
	if !ok || changed.Segments[0] != a.Segments[0] || changed.Segments[1].EvidenceID != 2 || a.Segments[1] == changed.Segments[1] {
		t.Fatal("mutation")
	}
	if _, err := Project(m, changed); err != nil {
		t.Fatal(err)
	}
	if _, i := repairInput(m, changed); i >= 0 {
		t.Fatal("repeat")
	}
	if _, ok := applyRepair(m, a, []byte(`{"text":"Подмена.","evidence_id":1}`)); ok {
		t.Fatal("override")
	}
	changed.Segments[1].Text = "Для тарифа установили 123 валидатора."
	if _, err := Project(m, changed); err == nil {
		t.Fatal("number")
	}
}
