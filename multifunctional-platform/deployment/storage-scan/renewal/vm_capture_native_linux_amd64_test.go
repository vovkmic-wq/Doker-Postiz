package renewal

import (
	"context"
	"io"
	"strings"
	"testing"
)

func TestNativeDBIdentity(t *testing.T) {
	for _, mode := range []string{"ok", "alias", "db", "system", "failed", "cancel"} {
		t.Run(mode, func(t *testing.T) {
			c := nativeCapture{pins: quietFixture()}
			ctx, cancel := context.WithCancel(t.Context())
			defer cancel()
			n := 0
			run := func(ctx context.Context, _ io.Reader, args ...string) ([]byte, error) {
				if ctx.Err() != nil {
					return nil, ctx.Err()
				}
				p := c.pins[n/2]
				n++
				if n%2 == 1 {
					if args[0] != "inspect" || args[2] != p.Alias {
						t.Fatal(args)
					}
					if mode == "alias" {
						return []byte("other"), nil
					}
					if mode == "cancel" {
						cancel()
					}
					return []byte(p.ContainerID + "\n"), nil
				}
				if args[0] != "exec" || args[1] != p.ContainerID || !strings.HasPrefix(args[len(args)-1], "begin read only;") {
					t.Fatal(args)
				}
				if mode == "failed" {
					return nil, badBinding
				}
				if mode == "db" {
					p.DB += "x"
				}
				if mode == "system" {
					p.SystemIdentifier += "1"
				}
				return []byte(p.User + "|" + p.DB + "|" + p.SystemIdentifier + "\n"), nil
			}
			if e := c.checkDB(ctx, run); (e == nil) != (mode == "ok") || e == nil && n != 6 {
				t.Fatalf("calls=%d err=%v", n, e)
			}
		})
	}
}

func TestNativePlanRejectUnpinned(t *testing.T) {
	if _, e := nativePlan(document{}, []byte("guest")); e == nil {
		t.Fatal("untrusted guest")
	}
}
