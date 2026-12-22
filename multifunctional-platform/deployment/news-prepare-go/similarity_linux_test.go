package prepare

import (
	"strconv"
	"strings"
	"testing"
)

func TestSimilarityAgainstPython(t *testing.T) {
	seq := func(i, n int) []rune {
		var result []rune
		for k := 0; k < n; k++ {
			result = append(result, rune(1072+((k*k+i*k+7*i)%29)))
		}
		return result
	}
	var results strings.Builder
	// Python difflib.SequenceMatcher default autojunk, sum of matching block sizes.
	for i := 0; i < 160; i++ {
		n, ok := matchingRunes(seq(i, 40+i), seq(i+1, 60+2*i))
		if !ok {
			t.Fatal(i)
		}
		results.WriteString(strconv.Itoa(n) + ",")
	}
	if sha([]byte(results.String())) != "418c92489740abbb1f518b9cf1bf375534bc066c0208d9b9d3c129de04437552" {
		t.Fatal("difflib mismatch")
	}
	if !needsCluster("В городе 25 школ", "25 schools") || needsCluster("В городе 25 школ", "26 schools") || !needsCluster("абвгд", "абвеж") || needsCluster("абвгд", "агжве") {
		t.Fatal("threshold")
	}
}

func TestReorderedIncident(t *testing.T) {
	a := "В 23:30 начали ремонт трубопровода диаметром 400 мм. Жителей Васильевского острова предупредили об ограничении отопления до 20:30."
	b := "Теплоснабжение домов Васильевского острова восстановят к 20:30. С 23:30 специалисты меняют участок трубопровода диаметром 400 мм."
	if !needsCluster(a, b) || !needsCluster(b, a) {
		t.Fatal("missed reordered incident")
	}
	if needsCluster(a, "Концерт в 20:30, окончание в 23:30. В зале 400 зрителей.") {
		t.Fatal("schedule alone")
	}
}
