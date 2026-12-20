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
	return projectCurrent(m, a, false)
}

func replayProjection(m Material, a Raw, v3 bool) (Draft, error) {
	if v3 {
		return projectCurrent(m, a, true)
	}
	return Project(m, a)
}

func projectCurrent(m Material, a Raw, v3 bool) (Draft, error) {
	d, err := projectPolicy(m, a, v3)
	if err == nil && a.Links != nil {
		if v3 && d.Title != m.Title && !signedValuesMatch(d.Title, d.Body) {
			return Draft{}, quoteErr
		}
		for _, c := range d.Claims {
			if v3 && !signedValuesMatch(c.Text, c.Quote) {
				return Draft{}, quoteErr
			}
			if e := modeEvidence(c.Text, c.Quote); e != nil {
				return Draft{}, e
			}
		}
	}
	return d, err
}
