package main

import (
	"context"
	"errors"
	"fmt"
	prepare "news113/news-prepare"
	"os"
	"os/signal"
	"syscall"
	"time"
)

// A checkpoint may restart writers while the previous storage receipt is
// stale. Stay alive without taking leadership or reporting readiness.
func configure(ctx context.Context, probe bool, delay time.Duration, check func(context.Context) error) error {
	for {
		if ctx.Err() != nil {
			return ctx.Err()
		}
		attempt, cancel := context.WithTimeout(ctx, 20*time.Second)
		err := check(attempt)
		cancel()
		if probe || !errors.Is(err, prepare.ErrAdmission) {
			return err
		}
		fmt.Fprintln(os.Stderr, "NEWS_GO_WAITING_FOR_STORAGE_ADMISSION")
		select {
		case <-ctx.Done():
			return ctx.Err()
		case <-time.After(delay):
		}
	}
}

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
	stop()
	if configure(ctx, probe, 15*time.Second, c.Configure) != nil {
		return !probe && ctx.Err() != nil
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
