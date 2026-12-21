package prepare

import "strings"

const selectiveV3 = "selective-v3"

func policyRoute(m Material, d Draft, repaired, v3 bool) ReviewRoute {
	if !v3 {
		return checkedRoute(m, d, repaired)
	}
	return labelledV3(routeV3(m, d, repaired), repaired)
}

func labelledV3(r ReviewRoute, repaired bool) ReviewRoute {
	if repaired {
		r.Reason = "repair:" + r.Reason
	}
	r.Reason = selectiveV3 + ":" + r.Reason
	return r
}

// Only retain a stricter historical hold. A previous comparison must never
// authorize skipping a check required by the current policy.
func replayRoute(m Material, d Draft, repaired, v3 bool, saved ReviewRoute) ReviewRoute {
	current := policyRoute(m, d, repaired, v3)
	if v3 && current.Mode == "skipped" && (saved.Mode == "manual" || saved.Mode == "required") {
		prior := labelledV3(routeV3Using(m, d, repaired, func(a, b string) bool {
			return equivalentUsing(a, b, v3Aligned)
		}), repaired)
		if prior.Mode == "required" && prior.Reason == saved.Reason {
			return prior
		}
	}
	return current
}

// Only new decisions use the runtime switch. Historical routes remain replayable.
func activeRoute(r ReviewRoute) ReviewRoute {
	if reserved() && r.Mode == "required" {
		r.Mode = "manual"
	}
	return r
}

// NativeReplay independently verifies the policy and repair against the actual claim.
func matchesPolicyRoute(m Material, d Draft, r ReviewRoute) bool {
	v3 := strings.HasPrefix(r.Reason, selectiveV3+":")
	repaired := r.Reason == "targeted_repair" || strings.HasPrefix(r.Reason, selectiveV3+":repair:")
	if r.Mode == "manual" {
		r.Mode = "required"
	}
	return r == replayRoute(m, d, repaired, v3, r)
}
