package prepare

import "testing"

func TestQuotedYearRange(t *testing.T) {
	q := "«Чижик» выйдет на рынок Петербурга в 2027-28 годах, сообщила президент X5 Екатерина Лобачева."
	for _, line := range []string{"Сеть выйдет на рынок в 2027-2028 годах.", "X5 планирует выход в 2027–2028 годах.", "Выход в 2027-28 годах."} {
		if !hasNumbers(line, q) {
			t.Errorf("rejected %s", line)
		}
	}
	for _, line := range []string{"В 2027-2029 годах.", "В 2028 году.", "В 2027-2028 годах откроют 200 магазинов.", "В 2027-2028 годах и в 2028 году.", "В 2027-2028 годах было 28 магазинов.", "В 2027-2028 помещениях."} {
		if hasNumbers(line, q) {
			t.Errorf("accepted %s", line)
		}
	}
	for _, wrong := range []string{"В 2027-28 домах.", "В 2027-29 годах.", "В 12027-28 годах.", "В 2027-28 годахX."} {
		if hasNumbers("В 2027-2028 годах.", wrong) {
			t.Errorf("accepted evidence %s", wrong)
		}
	}
}
