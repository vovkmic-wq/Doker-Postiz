package prepare

import (
	"fmt"
	"math/big"
	"regexp"
	"strconv"
	"strings"
	"time"
)

var calendarDate = regexp.MustCompile(`\b([0-3]?[0-9])(?:[.]([01]?[0-9])[.]| (января|февраля|марта|апреля|мая|июня|июля|августа|сентября|октября|ноября|декабря) )([12][0-9]{3})\b`)
var months = strings.Fields("января февраля марта апреля мая июня июля августа сентября октября ноября декабря")
var quantity = regexp.MustCompile(`(?:[0-9]{1,3}(?: [0-9]{3})+|[0-9]+)(?:[.,][0-9]+)?`)

var signedValue = regexp.MustCompile(`(?:[+−] *|(?:^|[^\pL\pN])(?:(?:минус|плюс|[-–]) *|—))$`)
var countIntro = regexp.MustCompile(`(?:^|[^\pL])(?:среди них|из них|в их числе) [-–] $`)
var countNoun = regexp.MustCompile(`^ (?:школ(?:а|ы)?|детск(?:ий сад|их сада|их садов)|объект(?:а|ов)?|учреждени(?:е|я|й))(?:$|[^\pL])`)
var spacedRange = regexp.MustCompile(`[0-9] *– *$`)

func signedValuesMatch(line, source string) bool {
	signs := func(s string) map[string]string {
		out := map[string]string{}
		s = strings.Join(strings.Fields(strings.ToLower(s)), " ")
		for _, p := range quantity.FindAllStringIndex(s, -1) {
			// Fields collapsed whitespace. All recognised sign and list
			// prefixes fit in 64 bytes, even with Cyrillic letters.
			prefix := s[max(0, p[0]-64):p[0]]
			sign := "unsigned"
			if match := signedValue.FindString(prefix); match != "" {
				token := strings.TrimSpace(match)
				switch {
				case token == "+" || strings.HasSuffix(token, "плюс"):
					sign = "+"
				case spacedRange.MatchString(prefix):
					// A numeric interval uses an en dash, not a minus sign.
				case countIntro.MatchString(prefix) && countNoun.MatchString(s[p[1]:]):
					// A separated dash introduces an explicit list of counts.
				default:
					sign = "-"
				}
			}
			key := strings.ReplaceAll(strings.ReplaceAll(s[p[0]:p[1]], " ", ""), ",", ".")
			if strings.Contains(key, ".") {
				key = strings.TrimSuffix(strings.TrimRight(key, "0"), ".")
			}
			key = strings.TrimLeft(key, "0")
			if key == "" {
				key = "0"
			}
			if old := out[key]; old != "" && old != sign {
				if old == "-" || sign == "-" || old == "ambiguous" {
					sign = "ambiguous"
				} else {
					sign = "+"
				}
			}
			out[key] = sign
		}
		return out
	}
	a, b := signs(line), signs(source)
	for k, v := range a {
		if v == "ambiguous" || b[k] == "ambiguous" || v == "unsigned" && b[k] == "-" || v != "unsigned" && b[k] != v {
			return false
		}
	}
	return true
}

var scaleWord = regexp.MustCompile(`^ (тыс|тысяч[аи]?|млн|миллион(?:а|ов)?|млрд|миллиард(?:а|ов)?)(?:\.|\b|$|[^\pL])`)
var measureWord = regexp.MustCompile(`^ *(км/ч|км²|м²|км|километр(?:а|ов)?|м|метр(?:а|ов)?|руб|рубл(?:ь|я|ей)|₽|%|процент(?:а|ов)?)(?:$|[^\pL\pN/])`)
var limitPrefix = regexp.MustCompile(`(?:^|[^\pL])(более чем|более|менее чем|менее|около|почти|свыше|не менее|не более|до|от|выше|ниже) $`)

// Without a year, compare the day and month together, never as a bare count.
var shortDate = regexp.MustCompile(`\b([0-3]?[0-9]) (января|февраля|марта|апреля|мая|июня|июля|августа|сентября|октября|ноября|декабря)(?:$|[^\pL])`)

func factTokens(s string) ([]string, bool) {
	s = strings.Join(strings.Fields(strings.ToLower(s)), " ")
	var out []string
	valid := true
	s = calendarDate.ReplaceAllStringFunc(s, func(raw string) string {
		p := calendarDate.FindStringSubmatch(raw)
		day, _ := strconv.Atoi(p[1])
		month, _ := strconv.Atoi(p[2])
		year, _ := strconv.Atoi(p[4])
		for i, v := range months {
			if p[3] == v {
				month = i + 1
			}
		}
		d := time.Date(year, time.Month(month), day, 0, 0, 0, 0, time.UTC)
		if d.Day() != day || int(d.Month()) != month {
			valid = false
		}
		out = append(out, "date:"+d.Format("2006-01-02"))
		return " дата "
	})
	s = shortDate.ReplaceAllStringFunc(s, func(raw string) string {
		p := shortDate.FindStringSubmatch(raw)
		day, _ := strconv.Atoi(p[1])
		for i, month := range months {
			if month == p[2] {
				if time.Date(2000, time.Month(i+1), day, 0, 0, 0, 0, time.UTC).Day() != day {
					valid = false
				}
				out = append(out, fmt.Sprintf("day-month:%02d-%02d", i+1, day))
			}
		}
		return " " + strings.TrimPrefix(raw, p[1]+" "+p[2])
	})
	for _, p := range quantity.FindAllStringIndex(s, -1) {
		v := strings.ReplaceAll(strings.ReplaceAll(s[p[0]:p[1]], " ", ""), ",", ".")
		n, ok := new(big.Rat).SetString(v)
		if !ok {
			return nil, false
		}
		rest := s[p[1]:]
		if m := scaleWord.FindStringSubmatch(rest); m != nil {
			factor := int64(1000)
			if strings.HasPrefix(m[1], "миллион") || m[1] == "млн" {
				factor = 1000000
			}
			if strings.HasPrefix(m[1], "миллиард") || m[1] == "млрд" {
				factor = 1000000000
			}
			n.Mul(n, big.NewRat(factor, 1))
			rest = strings.TrimPrefix(rest[1+len(m[1]):], ".")
		}
		unit := ""
		if m := measureWord.FindStringSubmatch(rest); m != nil {
			unit = m[1]
			switch {
			case unit == "км" || strings.HasPrefix(unit, "километр"):
				unit = "м"
				n.Mul(n, big.NewRat(1000, 1))
			case strings.HasPrefix(unit, "метр"):
				unit = "м"
			case strings.HasPrefix(unit, "руб"):
				unit = "₽"
			case strings.HasPrefix(unit, "процент"):
				unit = "%"
			}
		}
		bound := ""
		if b := limitPrefix.FindStringSubmatch(s[:p[0]]); b != nil {
			bound = strings.TrimSuffix(b[1], " чем")
			if bound == "свыше" {
				bound = "более"
			}
		}
		out = append(out, fmt.Sprintf("%s:%s:%s", bound, n.RatString(), unit))
	}
	return out, valid
}

var datedAction = []*regexp.Regexp{
	regexp.MustCompile(` (?:введ|ввест|ввод|внедр)`),
	regexp.MustCompile(` (?:откр|откро)`),
	regexp.MustCompile(` (?:установ|устанавл|смонтир)`),
	regexp.MustCompile(` (?:запуст|запуск|старт)`),
}
var datedLine = regexp.MustCompile(`[0-9]+ (?:год[уае]?|гг?) `)

const countRange = `([1-9][0-9]{0,8})[–—-]([1-9][0-9]{0,8})`

var oldNewCounts = regexp.MustCompile(`(?:^|[^\pL])(?:раньше|ранее|прежде) [^\pN.!?]{0,80}` + countRange + `[^.!?\pN]{0,60} (?:теперь|сейчас) (?:[—–-] )?` + countRange + `(?:[ .,!;]|$)`)
var risingCounts = regexp.MustCompile(`(?:^|[^\pL])(?:выросло|увеличилось|возросло) с ` + countRange + ` до ` + countRange + `(?:[ .,!;]|$)`)

// Preserve the full counted subject, including units preceding the numbers.
const countedSubject = `(число(?: [а-яё-]+){0,8})`

var bareOldNew = regexp.MustCompile(`^(?:раньше|ранее|прежде) (?:` + countedSubject + ` )?было ` + countRange + `, (?:то )?(?:теперь|сейчас) (?:[—–-] )?` + countRange + `[.]?$`)
var bareGrowth = regexp.MustCompile(`^` + countedSubject + ` (?:выросло|увеличилось|возросло) с ` + countRange + ` до ` + countRange + `[.]?$`)

func sameGrowthSubject(line, quote string) bool {
	dst := bareGrowth.FindStringSubmatch(strings.ToLower(strings.TrimSpace(line)))
	src := bareOldNew.FindStringSubmatch(strings.ToLower(strings.TrimSpace(quote)))
	if dst == nil || src == nil {
		return false
	}
	return src[1] == dst[1] || (src[1] == "" && dst[1] == "число")
}

// Only a transition between two ordered, non-overlapping count ranges can
// turn "до" into a destination. Other bounds and units must still match.
func compareCountRanges(line, quote string, wanted, available []string) (bool, bool) {
	if len(wanted) != 4 || len(available) != 4 {
		return false, false
	}
	change := risingCounts.FindStringSubmatch(strings.ToLower(line))
	source := oldNewCounts.FindStringSubmatch(strings.ToLower(quote))
	if source == nil {
		if change != nil {
			original := risingCounts.FindStringSubmatch(strings.ToLower(quote))
			if original == nil || !strings.EqualFold(strings.TrimSpace(line), strings.TrimSpace(quote)) {
				return false, true
			}
			for i := range wanted {
				if original[i+1] != change[i+1] || wanted[i] != available[i] {
					return false, true
				}
			}
		}
		return false, false
	}
	if change == nil && !strings.EqualFold(strings.TrimSpace(line), strings.TrimSpace(quote)) {
		src := bareOldNew.FindStringSubmatch(strings.ToLower(strings.TrimSpace(quote)))
		dst := bareOldNew.FindStringSubmatch(strings.ToLower(strings.TrimSpace(line)))
		if src == nil || dst == nil || src[1] != dst[1] {
			return false, true
		}
	}
	if change != nil && (!sameGrowthSubject(line, quote) ||
		v3Risk.MatchString(strings.ToLower(quote)) || v3Risk.MatchString(strings.ToLower(line)) ||
		strings.ContainsAny(quote+line, "+−%₽$€")) {
		return false, true
	}
	for i, value := range source[1:] {
		token := ":" + value + ":"
		if change == nil {
			if wanted[i] != available[i] {
				return false, true
			}
			continue
		}
		if change[i+1] != value || available[i] != token {
			return false, true
		}
		if i == 2 {
			token = "до" + token
		}
		if wanted[i] != token {
			return false, true
		}
		if i > 0 {
			prev, _ := strconv.Atoi(source[i])
			next, _ := strconv.Atoi(value)
			if prev >= next {
				return false, true
			}
		}
	}
	return true, true
}

func factNumbers(line, quote string) bool {
	if datedLine.MatchString(normal(line)) || calendarDate.MatchString(strings.ToLower(line)) {
		for _, action := range datedAction {
			if action.MatchString(normal(line)) && !action.MatchString(normal(quote)) {
				return false
			}
		}
	}
	line, quote = matchYearSpan(line, quote)
	wanted, ok := factTokens(line)
	if !ok {
		return false
	}
	available, ok := factTokens(quote)
	if !ok {
		return false
	}
	if valid, handled := compareCountRanges(line, quote, wanted, available); handled {
		return valid
	}
	for _, v := range wanted {
		found := false
		for _, a := range available {
			if v == a || (strings.HasPrefix(v, "day-month:") && strings.HasPrefix(a, "date:") && strings.HasSuffix(a, "-"+strings.TrimPrefix(v, "day-month:"))) {
				found = true
				break
			}
		}
		if !found {
			return false
		}
	}
	return true
}
