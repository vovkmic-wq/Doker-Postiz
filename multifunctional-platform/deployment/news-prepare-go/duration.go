package prepare

import "strings"

// Apply only to new drafts. Historical projections must remain replayable.
func durationConflict(d Draft) bool {
	flags := func(text string) (bool, bool) {
		s := normal(text)
		return strings.Contains(s, " временно ") || strings.Contains(s, " на время "),
			strings.Contains(s, " навсегда ") || strings.Contains(s, " на постоянной основе ") || strings.Contains(s, " постоянно ")
	}
	titleTemp, titlePerm := flags(d.Title)
	bodyTemp, bodyPerm := false, false
	for _, c := range d.Claims {
		temp, perm := flags(c.Quote)
		ct, cp := flags(c.Text)
		if temp && cp || perm && ct {
			return true
		}
		bodyTemp = bodyTemp || temp || ct
		bodyPerm = bodyPerm || perm || cp
	}
	return titleTemp && bodyPerm && !bodyTemp || titlePerm && bodyTemp && !bodyPerm
}
