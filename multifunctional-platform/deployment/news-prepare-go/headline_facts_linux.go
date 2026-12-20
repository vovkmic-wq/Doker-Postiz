package prepare

import (
	"regexp"
	"strconv"
	"strings"
)

// A headline without a full stop is not a sentence fragment from the
// article. Require an exact first-line binding, a corroborating sentence
// and the same complete constituent groups in both generated strings.
func equivalentLead(m Material, d Draft) bool {
	if len(d.Claims) != 1 || len(d.Support) != 1 || len(d.Support[0]) != 1 || d.Support[0][0] != (Support{1, m.Title}) {
		return false
	}
	c := d.Claims[0]
	if c.MaterialID != m.ID || c.Quote != m.Title || d.Body != c.Text+"\n\n"+footer(m.URL) || !strings.HasSuffix(c.Text, ".") {
		return false
	}
	r := channelLead(m)
	if r == nil || !(&factSet{source: m, rows: map[string]obj{"1": r}}).supports(d) {
		return false
	}
	// Extraction can retain a partial account for manual review. Automatic
	// routing additionally requires a fully understood supporting paragraph.
	parts, err := numberedSource(m.Text, false)
	if err != nil || len(parts) > 3 || len(parts) == 3 && !leadPhotoCredit.MatchString(strings.TrimSpace(parts["3"])) {
		return false
	}
	first := strings.TrimSpace(parts["2"])
	if namedVisit.MatchString(first) || routePlan.MatchString(first) {
		return false
	}
	place := strings.ToLower(str(r["place"]))
	object := strings.ToLower(str(r["object_or_context"]))
	action := strings.TrimSpace(str(r["qualifier"]) + " " + str(r["event"]))
	phrase := func(s string) string { return strings.ToLower(strings.TrimSuffix(strings.TrimSpace(s), ".")) }
	for _, s := range []string{d.Title, c.Text} {
		switch phrase(s) {
		case place + " " + object + " " + action, object + " " + place + " " + action, object + " " + action + " " + place, action + " " + object + " " + place:
		default:
			return false
		}
	}
	return true
}

// The evidence IDs are checked again on replay. The model cannot select an
// unseen fragment just because it exists in the original message.
func (f *factSet) supports(d Draft) bool {
	if f == nil {
		return true
	}
	if len(d.Support) == 0 || len(d.Support) != len(d.Claims) {
		return false
	}
	for _, group := range d.Support {
		if len(group) == 0 {
			return false
		}
		for _, ref := range group {
			if f.rows[strconv.Itoa(ref.ID)] == nil {
				return false
			}
		}
	}
	if len(f.rows) != 1 || channelLead(f.source) == nil {
		return true
	}
	if len(d.Claims) != 1 || len(d.Support[0]) != 1 || d.Support[0][0].Quote != f.source.Title {
		return false
	}
	row := f.rows["1"]
	for _, text := range []string{d.Title, d.Claims[0].Text} {
		n := " " + strings.TrimSuffix(strings.ToLower(strings.Join(strings.Fields(text), " ")), ".") + " "
		if leadCaveat.MatchString(n) || conditionalAction.MatchString(n) || abandoned.MatchString(n) {
			return false
		}
		if q := str(row["qualifier"]); q != "" && !strings.Contains(n, " "+q+" "+str(row["event"])+" ") {
			return false
		}
	}
	return true
}

// A channel lead is itself evidence only when it is also the first
// numbered fragment. Never turn arbitrary unparsed prose into a fact.
var localLead = regexp.MustCompile(`^(?:[\x{1F300}-\x{1FAFF}]\x{FE0F}? )?(В (?:[А-ЯЁ][а-яё-]+ районе|Петербурге|Санкт-Петербурге|Ленобласти|Ленинградской области|Выборге|Гатчине|Всеволожске|Колпино|Кронштадте)|В (?:семейном |районном )?МФЦ в (?:Ленобласти|Петербурге)) (?:(могут|планируют|намерены) (продлить|построить|отремонтировать|открыть|реконструировать)|(устроили|организовали|провели)) ([А-Яа-яЁё-]+(?: [А-Яа-яЁё-]+){0,7})$`)
var planObject = regexp.MustCompile(`^(?:улицу|школу|парк|сквер|мост|проспект|дорогу|набережную|трассу|маршрут|станцию|линию)(?: [А-ЯЁ][а-яё-]+){0,3}$`)
var civicObject = regexp.MustCompile(`^(?:(?:новогодний|семейный|детский|праздничный) )?(?:праздник|концерт|фестиваль)(?: с [А-ЯЁ][а-яё-]+(?: [А-ЯЁ][а-яё-]+)?)?$`)
var leadCaveat = regexp.MustCompile(`(?i)(?:^|[^а-яё])(?:не\b|не(?:\s|$)|никогда|отказ|отмен|опроверг|вместо|лишь|только|при условии|если|однако|позже|якобы|пока|ошиб|неверн|передум|отлож|уточн|исправ|перен[её]с|планов нет|нет планов|противореч|сомн|фейк|зависит|несостоя|предварительн|слух|передум|возможно|вероятно|вопреки|кроме|за исключением|приостанов|но(?:\s|$))|[?!]`)

var conditionalAction = regexp.MustCompile(`(?i)(?:^|\s)(?:при условии|в случае|при наличии|в зависимости от|при получении|в случае одобрения|после согласования|если)(?:\s|$)`)
var abandoned = regexp.MustCompile(`(?i)(?:^|[^а-яё])(?:закрыт|отверг|отклони|прекра|заморо|аннулир|отозв|приостан|отмен|сорва|запрет|недостовер|неподтвержд|дезинформ|передума|приостанов|отказ|устарел)`)
var routePlan = regexp.MustCompile(`(?i)^новый (?:отрезок|участок) планируют проложить от [а-яё -]+ до [а-яё -]+\.$`)
var civicAction = regexp.MustCompile(`(?i)(?:^| )(?:прош[её]л|состоялся) (?:детский |новогодний |семейный |праздничный )?(концерт|фестиваль|праздник)\.$`)
var namedVisit = regexp.MustCompile(`^В гости к [А-Яа-яёЁ «»-]+ приехал ([А-ЯЁ][а-яё-]+ [А-ЯЁ][а-яё-]+)(?: из [А-Яа-яЁё -]+)?\.$`)

var regularName = regexp.MustCompile(`^[А-ЯЁ][а-яё]*[бвгджзклмнпрстфхцчшщ]$`)
var leadPhotoCredit = regexp.MustCompile(`^Фото: (?:редакция|пресс-служба|[А-ЯЁ][а-яё-]+ [А-ЯЁ][а-яё-]+)$`)
var cancelledDetail = regexp.MustCompile(`(?i)(?:утратил[аио]? силу|снят[аоы]? с рассмотрения|сняли с рассмотрения|аннулирован|лиш[её]н силы)`)
var visitCity = regexp.MustCompile(`(?i) в (?:Выборге|Гатчине|Петербурге|Санкт-Петербурге|Всеволожске|Колпино|Кронштадте|Москве)(?: |$)`)

func corroborated(place, action, object, first string) bool {
	lower := strings.ToLower(first)
	if action == "продлить" && strings.HasPrefix(object, "улицу ") && routePlan.MatchString(first) {
		return true
	}
	if action == "построить" {
		genitive := map[string]string{"школу": "школы", "мост": "моста", "дорогу": "дороги", "станцию": "станции", "парк": "парка", "сквер": "сквера"}
		if name, ok := genitive[object]; ok && (lower == "проект "+name+" представили на обсуждение." || lower == "проект строительства "+name+" представили на обсуждение.") {
			return true
		}
	}
	if guest := namedVisit.FindStringSubmatch(first); guest != nil {
		if city := visitCity.FindString(first); city != "" && !strings.EqualFold(strings.TrimSpace(city), place) {
			return false
		}
		// Only the regular consonant-final instrumental form is supported.
		_, with, ok := strings.Cut(object, " с ")
		if !ok {
			return false
		}
		names, forms := strings.Fields(guest[1]), strings.Fields(with)
		if len(names) != len(forms) {
			return false
		}
		for i, name := range names {
			if !regularName.MatchString(name) || forms[i] != name+"ом" {
				return false
			}
		}
		return true
	}
	if event := civicAction.FindStringSubmatch(first); event != nil {
		prefix := strings.TrimSpace(strings.TrimSuffix(first, event[0]))
		_, description, _ := strings.Cut(strings.TrimSpace(event[0]), " ")
		return strings.TrimSuffix(description, ".") == object && (prefix == "" || prefix == place)
	}
	return action != "" && lower == strings.ToLower(place)+" планируют "+action+" "+strings.ToLower(object)+"."
}

func channelLead(m Material) obj {
	if !strings.HasPrefix(m.URL, "https://t.me/") && !strings.HasPrefix(m.URL, "https://max.ru/") {
		return nil
	}
	title, rest, ok := strings.Cut(strings.ReplaceAll(m.Text, "\r\n", "\n"), "\n\n")
	if !ok || title != m.Title || strings.Count(m.Text, title) != 1 || leadCaveat.MatchString(rest) || v3GlobalRisk.MatchString(strings.ToLower(m.Text)) {
		return nil
	}
	parts, err := numberedSource(m.Text, false)
	if err != nil || strings.TrimSpace(parts["1"]) != title || !sentence.MatchString(strings.TrimSpace(parts["2"])) {
		return nil
	}
	h := localLead.FindStringSubmatch(title)
	if h == nil {
		return nil
	}
	first := strings.TrimSpace(parts["2"])
	if abandoned.MatchString(rest) || cancelledDetail.MatchString(rest) || conditionalAction.MatchString(rest) || !corroborated(h[1], h[3], h[5], first) {
		return nil
	}
	row := obj{"place": h[1], "object_or_context": h[5]}
	if h[2] != "" {
		if !planObject.MatchString(h[5]) {
			return nil
		}
		row["qualifier"] = h[2]
		row["event"] = h[3]
	} else {
		if !civicObject.MatchString(h[5]) {
			return nil
		}
		row["event"] = h[4]
	}
	return row
}
