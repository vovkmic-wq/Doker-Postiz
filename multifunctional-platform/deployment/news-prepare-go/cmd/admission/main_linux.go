// Read-only compatibility check. No DB credentials or model endpoints required.
package main

import (
	"context"
	"encoding/json"
	"fmt"
	prep "news113/news-prepare"
	"os"
)

func main() {
	ctx := context.Background()
	a, e := prep.RuntimeAuthority()
	if e != nil {
		fmt.Println("BINDING_INVALID")
		os.Exit(1)
	}
	pin, e := a.ActiveReady(ctx)
	if e != nil {
		fmt.Println("READY_UNAVAILABLE")
		os.Exit(1)
	}
	t := prep.Task{Instance: os.Getenv("EDITORIAL_INSTANCE_ID"), Admission: pin}
	if e = a.WithReceipt(ctx, t, func(r json.RawMessage) error { fmt.Println(string(r)); return nil }); e != nil {
		fmt.Println("ADMISSION_REJECTED")
		os.Exit(1)
	}
}
