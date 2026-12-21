package prepare

import "testing"

func TestSignedValuesEvidence(t *testing.T) {
	const forecast = "Температура в Петербурге составит от 0 до +2 градусов, в Ленобласти — от –3 до +2 градусов."
	const mixed = "Днём -5 градусов, ночью +5 градусов."
	for _, tc := range []struct {
		name, line, source string
		want               bool
	}{
		{"forecast", "В Ленобласти от минус 3 до +2 градусов", forecast, true},
		{"lost_negative", "В Ленобласти от 3 до +2 градусов", forecast, false},
		{"negative_space", "До 3 градусов", "До - 3 градусов", false},
		{"negative_spaced_en", "До 3 градусов", "До – 3 градусов", false},
		{"negative_attached_em", "До 3 градусов", "До —3 градусов", false},
		{"ambiguous_reversed", "Утром 5 градусов", "Утром +5 и ночью -5 градусов", false},
		{"ambiguous_unrelated", "Ветер 7 м/с", mixed + " Ветер 7 м/с.", true},
		{"list_attached", "В их числе 28 школ", "Среди них -28 школ", false},
		{"positive_decimal", "До плюс 5,0 градусов", "До +5 градусов", true},
		{"negative_nonbreaking", "До −3 градусов", "До –\u00a03 градусов", true},
		{"ambiguous", "Днём 5 градусов", mixed, false},
		{"ambiguous_signed", "Днём +5 градусов", mixed, false},
		{"ambiguous_decimal", "Днём 5 градусов", "Днём −5,0 градусов, ночью +5 градусов", false},
		{"negative_repeat", "Утром −5, вечером 5", "Утром −5, вечером −5", false},
		{"list", "В их числе 28 школ", "Среди них - 28 школ на 23,3 тысячи мест", true},
		{"list_negative", "В их числе 28 школ", "Среди них − 28 школ", false},
		{"list_not_count", "Среди них 3 градуса", "Среди них - 3 градуса", false},
		{"range", "Ветер 5–10 м/с", "Ветер 5-10 м/с", true},
		{"range_spaced", "Ветер 5–10 м/с", "Ветер 5 – 10 м/с", true},
		{"real_minus", "Разность 5 и 3", "Разность 5−3", false},
		{"real_plus", "До +5", "До минус 5", false},
		{"year", "В 2027–2028 годах", "В 2027-28 годах", true},
		{"grouped", "Расходы 5000 рублей", "Расходы −5 000 рублей", false},
	} {
		t.Run(tc.name, func(t *testing.T) {
			if got := signedValuesMatch(tc.line, tc.source); got != tc.want {
				t.Fatal(got)
			}
		})
	}
}
