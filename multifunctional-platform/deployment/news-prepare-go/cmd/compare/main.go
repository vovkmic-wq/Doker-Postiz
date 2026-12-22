// compare validates a synthetic writer response without a DB or model service.
package main

import (
	"encoding/json"
	"io"
	prepare "news113/news-prepare"
	"os"
	"time"
)

func main() {
	b, e := io.ReadAll(io.LimitReader(os.Stdin, 1<<20+1))
	var v struct {
		Source struct {
			ID, Language, URL, Title, Text string
			Published                      int64 `json:"published_at"`
		}
		Raw prepare.Raw
	}
	if e != nil || len(b) > 1<<20 || json.Unmarshal(b, &v) != nil {
		os.Exit(2)
	}
	m := prepare.Material{ID: v.Source.ID, Language: v.Source.Language, URL: v.Source.URL, Text: v.Source.Text, Title: v.Source.Title, Published: time.Unix(v.Source.Published, 0)}
	d, e := prepare.Project(m, v.Raw)
	if e != nil {
		json.NewEncoder(os.Stdout).Encode(map[string]string{"reason": e.Error()})
		os.Exit(1)
	}
	if json.NewEncoder(os.Stdout).Encode(d) != nil {
		os.Exit(3)
	}
}
