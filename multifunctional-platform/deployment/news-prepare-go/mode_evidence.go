package prepare

import (
	"errors"
	"regexp"
	"strings"
)

var operatingMode = regexp.MustCompile(` в (?:прифронтовом|чрезвычайном|аварийном|усиленном|особом|штатном) режиме `)
var deFacto = regexp.MustCompile(` (?:фактически|по сути|на деле) `)

// Проверяем режим работы в той же опоре. Другие детали источника
// можно опустить, когда заметка не утверждает ничего о режиме.
func modeEvidence(line, quote string) error {
	for _, match := range operatingMode.FindAllString(normal(line), -1) {
		found := false
		for _, ref := range strings.Split(quote, "\n") {
			if !strings.Contains(normal(ref), match) {
				continue
			}
			found = true
			if deFacto.MatchString(normal(ref)) && !deFacto.MatchString(normal(line)) {
				return errors.New("NEWS_RU_QUALIFIER_CHANGED")
			}
		}
		if !found {
			return quoteErr
		}
	}
	return nil
}

// Исторические квитанции по-прежнему проверяет исходная Project.
func projectNew(m Material, a Raw) (Draft, error) {
	d, err := Project(m, a)
	if err == nil && a.Links != nil {
		for _, c := range d.Claims {
			if e := modeEvidence(c.Text, c.Quote); e != nil {
				return Draft{}, e
			}
		}
	}
	return d, err
}
