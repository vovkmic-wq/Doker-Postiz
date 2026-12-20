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

var signedValue = regexp.MustCompile(`(?:^|[^\pL\pN])([+−-]|минус|плюс)\s*([0-9]+(?:[.,][0-9]+)?)`)

func signedValuesMatch(line, source string) bool {
	signs := func(s string) map[string]string {
		out := map[string]string{}
		for _, match := range signedValue.FindAllStringSubmatch(strings.ToLower(s), -1) {
			sign := "+"
			if match[1] != "+" && match[1] != "плюс" {
				sign = "-"
			}
			key := strings.ReplaceAll(match[2], ",", ".")
			if old := out[key]; old != "" && old != sign {
				sign = "ambiguous"
			}
			out[key] = sign
		}
		return out
	}
	a, b := signs(line), signs(source)
	for k, v := range a {
		if v == "ambiguous" || b[k] != v {
			return false
		}
	}
	for _, k := range quantity.FindAllString(line, -1) {
		key := strings.ReplaceAll(k, ",", ".")
		if b[key] == "-" && a[key] != "-" {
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
