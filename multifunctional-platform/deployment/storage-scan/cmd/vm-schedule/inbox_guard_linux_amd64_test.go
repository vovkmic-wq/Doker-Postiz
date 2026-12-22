package main

import (
	"errors"
	"strings"
	"testing"
)

func TestInboxIdle(t *testing.T) {
	for _, tc := range []struct {
		out  string
		err  error
		want string
	}{
		{"", nil, ""}, {strings.Repeat("a", 64), nil, "MAINTENANCE_BUSY"}, {"?", nil, "MAINTENANCE_BUSY"}, {"", errors.New("offline"), "CHECKPOINT_INBOX_STATE_UNKNOWN"},
	} {
		err := inboxIdle(func(tool string, args ...string) (string, error) {
			if tool != "/usr/bin/docker" || strings.Join(args, " ") != "--host=unix:///var/run/docker.sock ps -aq --no-trunc --filter name=^/news113-inbox-once$" {
				t.Fatal(args)
			}
			return tc.out, tc.err
		})
		if err == nil && tc.want != "" || err != nil && err.Error() != tc.want {
			t.Fatal(err)
		}
	}
}
