package main

import (
	"context"
	"fmt"
	prepare "news113/news-prepare"
	"os"
	"os/signal"
	"syscall"
	"time"
)

func run() bool {
	ctx, cancel := signal.NotifyContext(context.Background(), syscall.SIGTERM, os.Interrupt)
	defer cancel()
	probe, health := false, false
	if len(os.Args) > 2 {
		return false
	}
	if len(os.Args) == 2 {
		switch os.Args[1] {
		case "--healthcheck":
			health = true
		case "--preflight":
			probe = true
		default:
			return false
		}
	}
	c := prepare.PreparationCycle{Instance: os.Getenv("EDITORIAL_INSTANCE_ID")}
	start, stop := context.WithTimeout(ctx, 20*time.Second)
	defer stop()
	if c.OpenDatabases(start, probe || health) != nil {
		return false
	}
	defer c.CloseDatabases()
	if health {
		return c.Health(start)
	}
	if c.Configure(start) != nil {
		return false
	}
	if probe {
		fmt.Println("NEWS_GO_SETTINGS_GRANTS_STORAGE_OK")
		return true
	}
	return c.Serve(ctx) == nil || ctx.Err() != nil
}
func main() {
	if !run() {
		fmt.Fprintln(os.Stderr, "NEWS_GO_WORKER_NOT_READY")
		os.Exit(1)
	}
}
