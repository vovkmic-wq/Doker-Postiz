package prepare

import "strings"

const selectiveV3 = "selective-v3"

func policyRoute(m Material, d Draft, repaired, v3 bool) ReviewRoute {
	if !v3 {
		return checkedRoute(m, d, repaired)
	}
	r := routeV3(m, d, repaired)
	if repaired {
		r.Reason = "repair:" + r.Reason
	}
	r.Reason = selectiveV3 + ":" + r.Reason
	return r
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
	return r == policyRoute(m, d, repaired, v3)
}
