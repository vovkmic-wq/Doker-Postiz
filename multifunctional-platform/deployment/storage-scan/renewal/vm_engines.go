package renewal

import "regexp"

var enginePGName = regexp.MustCompile("^[a-z_][a-z0-9_]{0,62}$")
var engineImage = regexp.MustCompile("^sha256:[0-9a-f]{64}$")

// The restore tool associates dumps with database names by position.
func baselineEngines(baseline []byte) (map[string]string, map[string][]string, error) {
	rows := map[string]document{}
	for _, item := range list(object(decode(baseline)["plan"])["components"]) {
		row := object(item)
		name, _ := row["component_id"].(string)
		if name == "" || rows[name] != nil {
			return nil, nil, invalidInputs
		}
		rows[name] = row
	}
	ids := map[string]string{}
	dbs := map[string][]string{}
	for group, parts := range map[string][]string{
		"news":         {"news-roles", "news-0"},
		"control":      {"control-roles", "control-0"},
		"postiz":       {"postiz-roles", "postiz-0", "postiz-1"},
		"redis":        {"redis"},
		"elastic-repo": {"elastic-repo"},
	} {
		for i, name := range parts {
			row := rows[name]
			id, _ := row["container_id"].(string)
			if !shaPattern.MatchString(id) || i > 0 && ids[group] != id {
				return nil, nil, invalidInputs
			}
			ids[group] = id
			if i == 0 {
				continue
			}
			db, _ := row["database"].(string)
			if !enginePGName.MatchString(db) || db == "postgres" || db == "template0" || db == "template1" || i > 1 && dbs[group][0] == db {
				return nil, nil, invalidInputs
			}
			dbs[group] = append(dbs[group], db)
		}
	}
	return ids, dbs, nil
}

func EngineIDs(baseline []byte) (map[string]string, error) {
	ids, _, err := baselineEngines(baseline)
	return ids, err
}

func EngineBundle(baseline []byte, engines map[string]LiveEngine) ([]byte, error) {
	return engineBundle(baseline, engines, restoreProfile.engines)
}

func engineBundle(baseline []byte, engines map[string]LiveEngine, pin string) ([]byte, error) {
	ids, dbs, err := baselineEngines(baseline)
	if err != nil || len(engines) != len(ids) {
		return nil, invalidInputs
	}
	postgres := document{}
	for group := range ids {
		engine := engines[group]
		if !engineImage.MatchString(engine.Image) {
			return nil, invalidInputs
		}
		if databases, ok := dbs[group]; ok {
			if !enginePGName.MatchString(engine.Admin) {
				return nil, invalidInputs
			}
			postgres[group] = document{"image": engine.Image, "admin": engine.Admin, "databases": databases}
		}
	}
	raw := canonical(document{"postgres": postgres, "redis_image": engines["redis"].Image, "search_image": engines["elastic-repo"].Image})
	if digest(raw) != pin {
		return nil, invalidInputs
	}
	return raw, nil
}
