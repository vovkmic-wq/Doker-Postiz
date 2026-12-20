package prepare

import (
	"golang.org/x/text/cases"
	"regexp"
	"strings"
)

var clusterNumber = regexp.MustCompile(`\p{Nd}+(?:[.,]\p{Nd}+)*`)

var incidentClock = regexp.MustCompile(`\b(?:[01]?[0-9]|2[0-3]):[0-5][0-9]\b`)
var incidentNumber = regexp.MustCompile(`\b[0-9]{3,}\b`)
var incidentWord = regexp.MustCompile(`\p{L}{7,}`)

// Candidate selection only. Distinct shared details trigger the existing
// rights-checked comparison, never an automatic duplicate decision.
func sharedDetails(pattern *regexp.Regexp, a, b string, limit int) bool {
	seen := make(map[string]bool)
	for _, v := range pattern.FindAllString(a, -1) {
		seen[v] = true
	}
	if len(seen) < limit {
		return false
	}
	for _, v := range pattern.FindAllString(b, -1) {
		if seen[v] {
			delete(seen, v)
			limit--
			if limit == 0 {
				return true
			}
		}
	}
	return false
}

func needsCluster(text, other string) bool {
	if strings.Contains(text, ":") && strings.Contains(other, ":") &&
		sharedDetails(incidentClock, text, other, 2) &&
		sharedDetails(incidentNumber, text, other, 1) &&
		sharedDetails(incidentWord, strings.ToLower(text), strings.ToLower(other), 4) {
		return true
	}
	if parserSignal(text) != parserSignal(other) {
		numbers := map[string]bool{}
		for _, n := range clusterNumber.FindAllString(text, -1) {
			numbers[n] = true
		}
		for _, n := range clusterNumber.FindAllString(other, -1) {
			if numbers[n] {
				return true
			}
		}
	}
	a := []rune(strings.Join(strings.Fields(cases.Fold().String(text)), " "))
	b := []rune(cases.Fold().String(other))
	if 10*min(len(a), len(b)) < 3*(len(a)+len(b)) {
		return false
	}
	matched, ok := matchingRunes(a, b)
	return !ok || 10*matched >= 3*(len(a)+len(b))
}

// Match difflib.SequenceMatcher's earliest longest common block and autojunk
// on Unicode code points. A work limit routes expensive pairs to review.
func matchingRunes(a, b []rune) (int, bool) {
	positions := map[rune][]int{}
	for j, r := range b {
		positions[r] = append(positions[r], j)
	}
	if len(b) >= 200 {
		for r, p := range positions {
			if len(p) > len(b)/100+1 {
				delete(positions, r)
			}
		}
	}
	type span struct{ lo, hi, left, right int }
	pending := []span{{0, len(a), 0, len(b)}}
	total, budget := 0, 4000000
	lengths := make([]int, len(b)+1)
	stamps := make([]int, len(b)+1)
	step := 0
	for len(pending) > 0 {
		s := pending[len(pending)-1]
		pending = pending[:len(pending)-1]
		start, other, size := s.lo, s.left, 0
		step++
		for i := s.lo; i < s.hi; i++ {
			step++
			indices := positions[a[i]]
			budget -= len(indices) + 1
			if budget < 0 {
				return 0, false
			}
			// Reverse traversal preserves the previous row's diagonal.
			for k := len(indices) - 1; k >= 0; k-- {
				j := indices[k]
				if j >= s.right {
					continue
				}
				if j < s.left {
					break
				}
				n := 1
				if stamps[j] == step-1 {
					n += lengths[j]
				}
				lengths[j+1] = n
				stamps[j+1] = step
				if n > size || n == size && i-n+1 == start && j-n+1 < other {
					start, other, size = i-n+1, j-n+1, n
				}
			}
		}
		for start > s.lo && other > s.left && a[start-1] == b[other-1] {
			start--
			other--
			size++
		}
		for start+size < s.hi && other+size < s.right && a[start+size] == b[other+size] {
			size++
		}
		if size == 0 {
			continue
		}
		total += size
		if start > s.lo && other > s.left {
			pending = append(pending, span{s.lo, start, s.left, other})
		}
		if start+size < s.hi && other+size < s.right {
			pending = append(pending, span{start + size, s.hi, other + size, s.right})
		}
	}
	return total, true
}
