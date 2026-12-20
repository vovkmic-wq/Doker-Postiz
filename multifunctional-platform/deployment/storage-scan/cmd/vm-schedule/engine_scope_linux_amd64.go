package main

import (
	"encoding/json"
	"errors"
	"regexp"
	"slices"
	"sort"
	"strings"

	"news113/storage-scan/renewal"
)

const bindingFields = `[{{json .Id}},{{json (index .Config.Labels "com.docker.compose.project")}},{{json (index .Config.Labels "com.docker.compose.service")}},{{json .Image}},{{json .HostConfig.NetworkMode}},{{json .State.Running}}`
const bindingWriter = bindingFields + "]"

// Filter inside Docker's template. Never return the environment to the caller.
const bindingEngine = bindingFields + `{{range .Config.Env}}{{if eq (printf "%.14s" .) "POSTGRES_USER="}},{{json .}}{{end}}{{end}}]`

var bindingID = regexp.MustCompile("^[0-9a-f]{64}$")
var bindingName = regexp.MustCompile("^[A-Za-z0-9_][A-Za-z0-9_.-]*$")
var bindingInvalid = errors.New("NEWS_CHECKPOINT_DOCKER_BINDINGS_INVALID")

func bindingInspect(run checkpointExec, ids []string, engine bool) ([]renewal.LiveWriter, []string, error) {
	if len(ids) == 0 {
		return nil, nil, nil
	}
	format := bindingWriter
	if engine {
		format = bindingEngine
	}
	output, e := run("/usr/bin/docker", append([]string{"inspect", "--type", "container", "--format", format}, ids...)...)
	lines := strings.Split(strings.TrimSuffix(output, "\n"), "\n")
	if e != nil || len(lines) != len(ids) {
		return nil, nil, bindingInvalid
	}
	rows := make([]renewal.LiveWriter, len(ids))
	admins := make([]string, len(ids))
	for i, line := range lines {
		var row []any
		if json.Unmarshal([]byte(line), &row) != nil || !(len(row) == 6 || engine && len(row) == 7) || row[0] != ids[i] || row[5] != true {
			return nil, nil, bindingInvalid
		}
		p, pok := row[1].(string)
		s, sok := row[2].(string)
		image, _ := row[3].(string)
		network, _ := row[4].(string)
		hash, ok := strings.CutPrefix(image, "sha256:")
		if !pok || !sok || !ok || !bindingID.MatchString(hash) || network == "" {
			return nil, nil, bindingInvalid
		}
		rows[i] = renewal.LiveWriter{Project: p, Service: s, ID: ids[i], Image: image, Network: network}
		if len(row) == 7 {
			env, _ := row[6].(string)
			admin, ok := strings.CutPrefix(env, "POSTGRES_USER=")
			if !ok || !bindingName.MatchString(admin) {
				return nil, nil, bindingInvalid
			}
			admins[i] = admin
		}
	}
	return rows, admins, nil
}

// Require two matching scoped snapshots. Never inspect an unrelated container.
// The inbox image also contains the RSS worker. Its default entrypoint is
// the importer, so checking only the image would certify the wrong process.
func pollEntrypoint(run checkpointExec, id string) bool {
	out, err := run("/usr/bin/docker", "inspect", "--type", "container", "--format", `[{{json .Path}},{{json .Args}}]`, id)
	return err == nil && strings.TrimSpace(out) == `["/opt/venv/bin/python",["-B","-m","news_poll_runner"]]`
}

func dockerBindings(run checkpointExec, writers [][2]string, engines map[string]string) ([]renewal.LiveWriter, map[string]renewal.LiveEngine, error) {
	names := make([]string, 0, len(engines))
	for name, id := range engines {
		if name == "" || !bindingID.MatchString(id) {
			return nil, nil, bindingInvalid
		}
		names = append(names, name)
	}
	sort.Strings(names)
	engineIDs := make([]string, len(names))
	for i, name := range names {
		engineIDs[i] = engines[name]
	}
	pairs := map[[2]string]bool{}
	for _, pair := range writers {
		if !bindingName.MatchString(pair[0]) || !bindingName.MatchString(pair[1]) || pairs[pair] {
			return nil, nil, bindingInvalid
		}
		pairs[pair] = true
	}
	var prev, previousEngines []renewal.LiveWriter
	var previousAdmins []string
	for pass := 0; pass < 2; pass++ {
		ids := make([]string, len(writers))
		for i, pair := range writers {
			out, e := run("/usr/bin/docker", "ps", "--no-trunc", "--quiet", "--filter", "label=com.docker.compose.project="+pair[0], "--filter", "label=com.docker.compose.service="+pair[1])
			id := strings.TrimSuffix(out, "\n")
			if e != nil || !bindingID.MatchString(id) {
				return nil, nil, bindingInvalid
			}
			ids[i] = id
		}
		if pass == 1 {
			for i, id := range ids {
				if prev[i].ID != id {
					return nil, nil, bindingInvalid
				}
			}
		}
		current, _, e := bindingInspect(run, ids, false)
		if e != nil {
			return nil, nil, e
		}
		for i, w := range current {
			if writers[i] != [2]string{w.Project, w.Service} || w.Service == "news-poll-worker" && !pollEntrypoint(run, w.ID) {
				return nil, nil, bindingInvalid
			}
		}
		db, admins, e := bindingInspect(run, engineIDs, true)
		if e != nil {
			return nil, nil, e
		}
		if pass == 1 && (!slices.Equal(prev, current) || !slices.Equal(previousEngines, db) || !slices.Equal(previousAdmins, admins)) {
			return nil, nil, bindingInvalid
		}
		prev, previousEngines, previousAdmins = current, db, admins
	}
	result := make(map[string]renewal.LiveEngine, len(names))
	for i, n := range names {
		if n != "redis" && n != "elastic-repo" && previousAdmins[i] == "" {
			return nil, nil, bindingInvalid
		}
		result[n] = renewal.LiveEngine{Image: previousEngines[i].Image, Admin: previousAdmins[i]}
	}
	return prev, result, nil
}
