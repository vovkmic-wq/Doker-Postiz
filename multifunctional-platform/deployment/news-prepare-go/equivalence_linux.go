package prepare

import (
	"regexp"
	"strings"
)

// Keep location, object and time qualifiers in the comparison. Never apply
// actor or pronoun substitutions outside the corresponding event.
const locality = "(в (?:петербурге|ленобласти))"

var repaired = regexp.MustCompile("^" + locality + " отремонтировали (мост|тоннель)$")
var reroute = regexp.MustCompile("^(маршрут (?:трамвая|автобуса|троллейбуса)) " + locality + " временно изменился$")
var openedPublic = regexp.MustCompile("^" + locality + " для посетителей открылся ((?:новый )?(?:сквер|парк|сад)(?: на .+)?)$")
var resumed = regexp.MustCompile("^(утром|вечером|днём|ночью) по нему снова открыли движение$")
var worksCause = regexp.MustCompile("^это связано с ремонтом (.+)$")

func eventForm(text string) string {
	s := factForm(text)
	if strings.Contains(s, " открыли ") && strings.HasSuffix(s, " библиотеку") {
		s = strings.NewReplacer("новую ", "новая ", "районную ", "районная ").Replace(strings.TrimSuffix(s, "библиотеку")) + "библиотека"
	}
	if match := repaired.FindStringSubmatch(s); match != nil {
		s = match[1] + " завершили ремонт " + map[string]string{"мост": "моста", "тоннель": "тоннеля"}[match[2]]
	}
	s = reroute.ReplaceAllString(s, "$2 временно изменили $1")
	return openedPublic.ReplaceAllString(s, "$1 открыли $2")
}
func detailForm(first, text string) string {
	s := factForm(text)
	switch {
	case strings.HasSuffix(first, " библиотека") && strings.Contains(first, " открыли "):
		if strings.HasPrefix(s, "для посетителей подготовили ") && strings.HasSuffix(s, " с книгами") {
			return strings.Replace(s, "для посетителей ", "для читателей ", 1)
		}
	case strings.Contains(first, " завершили ремонт ") && (strings.HasSuffix(first, " моста") || strings.HasSuffix(first, " тоннеля")):
		return resumed.ReplaceAllString(s, "движение по нему возобновили $1")
	case strings.Contains(first, " временно изменили маршрут "):
		return worksCause.ReplaceAllString(s, "причиной стал ремонт $1")
	case strings.Contains(first, " открыли "):
		for _, noun := range []string{"сквер", "парк", "сад"} {
			if strings.Contains(first+" ", " "+noun+" ") && strings.Contains(s, " оборудовали дорожки") {
				s = strings.TrimSuffix(s, " для прогулок")
				if strings.HasPrefix(s, "на территории "+noun+"а ") {
					return "там " + strings.TrimPrefix(s, "на территории "+noun+"а ")
				}
			}
		}
	}
	return s
}
