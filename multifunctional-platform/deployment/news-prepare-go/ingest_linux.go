package prepare

import (
	"context"
	"database/sql"
	"errors"
	"golang.org/x/text/cases"
	"net/url"
	"regexp"
	"strings"
	"time"
)

var ErrCluster = errors.New("NEWS_CLUSTER_REVIEW_REQUIRED")
var ErrDuplicate = errors.New("NEWS_PREPARE_INGEST_DUPLICATE")
var unsafeEscape = regexp.MustCompile("(?i)%(2e|2f|5c|25)")

func articleAllowed(native obj, link string) bool {
	p := asMap(native["article_url_policy"])
	origin, e := url.Parse(str(p["origin"]))
	if e != nil || len(p) != 2 || origin.Scheme != "https" || origin.Hostname() == "" || origin.User != nil || origin.RawQuery != "" || origin.Fragment != "" || origin.Path != "" && origin.Path != "/" || origin.Port() != "" && origin.Port() != "443" {
		return false
	}
	u, e := url.Parse(link)
	if e != nil || u.Scheme != "https" || u.Hostname() != origin.Hostname() || u.Port() != "" && u.Port() != "443" || u.User != nil || u.Fragment != "" || unsafeEscape.MatchString(u.EscapedPath()) || strings.Contains(u.Path, "\\") || strings.Contains(link, "#") {
		return false
	}
	bad := func(path string) bool {
		for _, part := range strings.Split(path, "/") {
			if part == "." || part == ".." {
				return true
			}
		}
		return false
	}
	if bad(u.Path) {
		return false
	}
	matched := false
	for _, path := range ids(p["path_prefixes"]) {
		prefix := strings.TrimRight(path, "/")
		if prefix == "" || !strings.HasPrefix(path, "/") || strings.HasPrefix(path, "//") || strings.ContainsAny(path, "?#\\%") || bad(path) {
			return false
		}
		matched = matched || u.Path == prefix || strings.HasPrefix(u.Path, prefix+"/")
	}
	return matched
}

func textKey(text string) string {
	return sourceHashValue(strings.Join(strings.Fields(cases.Fold().String(text)), " "))
}

// Refuse ambiguous matches until the independent cluster decision is available.
// The multiset intersection is an upper bound on SequenceMatcher's match count.
func needsCluster(text, other string) bool {
	if parserSignal(text) != parserSignal(other) {
		return true
	}
	a := []rune(strings.Join(strings.Fields(cases.Fold().String(text)), " "))
	b := []rune(cases.Fold().String(other))
	count := map[rune]int{}
	for _, c := range a {
		count[c]++
	}
	common := 0
	for _, c := range b {
		if count[c] > 0 {
			common++
			count[c]--
		}
	}
	return 10*common >= 3*(len(a)+len(b))
}

func (j *PGJournal) PlanIngest(ctx context.Context, config, source, external string, windowDays int) error {
	if j.id != "" || j.Evidence != "" || j.Binding != (HubBinding{}) || j.Store.Hub == nil || config == "" || source == "" || external == "" || windowDays < 1 || windowDays > 36500 {
		return ErrScope
	}
	b := HubBinding{Config: config, Source: source, ExternalID: external}
	if e := j.Store.Hub.QueryRowContext(ctx, "SELECT gen_random_uuid()::text,gen_random_uuid()::text,gen_random_uuid()::text").Scan(&b.Story, &b.Material, &b.Job); e != nil {
		return e
	}
	j.Binding = b
	j.ingestDays = windowDays
	return nil
}

func (j *PGJournal) ingest(ctx context.Context, tx *sql.Tx) error {
	b, m, n := j.Binding, j.task.Source, j.Store.Native
	if j.state != "claimed" || j.index != 2 || j.ingestDays < 1 || n["id"] != b.Source || n["enabled"] != true || n["purpose"] != "news" || n["type"] != "rss" || !strings.HasPrefix(strings.ToLower(str(n["language_hint"])), "ru") || asMap(n["rights"])["verified"] != true || j.task.Channel["enabled"] != true || !articleAllowed(n, m.URL) || strings.TrimSpace(m.Text) == "" {
		return ErrScope
	}
	key := textKey(m.Text)
	var duplicate bool
	if err := tx.QueryRowContext(ctx, `SELECT EXISTS(SELECT FROM public.stories WHERE text_hash=$1) OR EXISTS(SELECT FROM public.materials WHERE text_hash=$1 OR (source_id=$2 AND external_id=$3))`, key, b.Source, b.ExternalID).Scan(&duplicate); err != nil {
		return err
	}
	if duplicate {
		return ErrDuplicate
	}
	now := float64(time.Now().UnixMicro()) / 1e6
	rows, err := tx.QueryContext(ctx, "SELECT text FROM public.stories WHERE created_at>=$1 ORDER BY created_at DESC,id LIMIT 20", now-float64(j.ingestDays)*86400)
	if err != nil {
		return err
	}
	defer rows.Close()
	for rows.Next() {
		var other string
		if e := rows.Scan(&other); e != nil {
			return e
		}
		if needsCluster(m.Text, other) {
			return ErrCluster
		}
	}
	if rows.Err() != nil {
		return rows.Err()
	}
	if _, err = tx.ExecContext(ctx, "INSERT INTO public.stories(id,text_hash,title,text,created_at) VALUES($1,$2,$3,$4,$5)", b.Story, key, m.Title, m.Text, now); err != nil {
		return err
	}
	if _, err = tx.ExecContext(ctx, `INSERT INTO public.materials(id,story_id,source_id,external_id,url,title,text,published_at,text_hash,language,created_at) VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9,'ru',$10)`, b.Material, b.Story, b.Source, b.ExternalID, m.URL, m.Title, m.Text, float64(m.Published.UnixMicro())/1e6, key, now); err != nil {
		return err
	}
	if _, err = tx.ExecContext(ctx, `INSERT INTO public.jobs(key,id,subject_id,config_id,kind,state,attempts,lease_until,due_at) VALUES($1,$2,$3,$4,'edit','queued',0,0,$5)`, "edit:main:"+b.Story+":"+b.Config, b.Job, b.Story, b.Config, now); err != nil {
		return err
	}
	_, err = tx.ExecContext(ctx, `INSERT INTO public.audit_events(id,actor,action,entity,details,at) VALUES(gen_random_uuid()::text,'collector','source_language_diagnostic',$1,$2::json,$3)`, "sha256:"+sourceHashValue(b.ExternalID), string(canon(obj{"source_id": b.Source, "parser_signal": m.Language, "evidence_sha256": j.Evidence})), now)
	return err
}
