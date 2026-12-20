package main

import (
	"context"
	"errors"
	prepare "news113/news-prepare"
	"testing"
	"time"
)

func TestStorageStartup(t *testing.T) {
	for _, tt := range []struct {
		probe   bool
		initial error
		calls   int
		want    error
	}{
		{false, prepare.ErrAdmission, 2, nil},
		{true, prepare.ErrAdmission, 1, prepare.ErrAdmission},
		{false, prepare.ErrScope, 1, prepare.ErrScope},
	} {
		n := 0
		err := configure(context.Background(), tt.probe, 0, func(ctx context.Context) error {
			n++
			if ctx.Err() != nil {
				t.Fatal("expired attempt context")
			}
			if n == 1 {
				return tt.initial
			}
			return nil
		})
		if !errors.Is(err, tt.want) || n != tt.calls {
			t.Fatalf("calls=%d err=%v", n, err)
		}
	}
}

func TestStorageWaitStops(t *testing.T) {
	ctx, cancel := context.WithCancel(context.Background())
	defer cancel()
	n := 0
	err := configure(ctx, false, time.Hour, func(context.Context) error {
		n++
		cancel()
		return prepare.ErrAdmission
	})
	if !errors.Is(err, context.Canceled) || n != 1 {
		t.Fatalf("calls=%d err=%v", n, err)
	}
}
