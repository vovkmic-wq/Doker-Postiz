package main

import (
	"bufio"
	"context"
	"errors"
	"fmt"
	"github.com/jackc/pgx/v5"
	"os"
	"regexp"
	"strconv"
	"strings"
	"time"
)

type control struct {
	config   *pgx.ConnConfig
	revision string
}

func (db control) connect(ctx context.Context) (*pgx.Conn, error) {
	c, e := pgx.ConnectConfig(ctx, db.config.Copy())
	if e != nil {
		return nil, errors.New("CONTROL_CONNECTION_FAILED")
	}
	return c, nil
}
func closeDB(c *pgx.Conn) error {
	ctx, cancel := context.WithTimeout(context.Background(), 3*time.Second)
	defer cancel()
	if c.Close(ctx) != nil {
		return errors.New("CONTROL_CLOSE_FAILED")
	}
	return nil
}
func (db control) snapshot(ctx context.Context) (activation, error) {
	c, e := db.connect(ctx)
	if e != nil {
		return activation{}, e
	}
	a, e := read(ctx, c, db.revision)
	return a, errors.Join(e, closeDB(c))
}
func (db control) apply(ctx context.Context, r int64, id, state string, ids []string) error {
	c, e := db.connect(ctx)
	if e != nil {
		return e
	}
	defer closeDB(c)
	return change(ctx, c, r, db.revision, id, state, ids)
}
func (db control) fence(ctx context.Context) (activation, func() error, error) {
	ctx, cancel := context.WithTimeout(ctx, 10*time.Second)
	defer cancel()
	c, e := db.connect(ctx)
	if e != nil {
		return activation{}, nil, e
	}
	if _, e = c.Exec(ctx, "SELECT pg_advisory_lock_shared(hashtextextended($1,0))", instance); e != nil {
		closeDB(c)
		return activation{}, nil, conflict
	}
	a, e := read(ctx, c, db.revision)
	if e != nil {
		closeDB(c)
		return activation{}, nil, e
	}
	// Session closure releases the advisory lock and removes the last client.
	return a, func() error { return closeDB(c) }, nil
}

type protocol struct{ r *bufio.Reader }

func (p protocol) send(line string) error { _, e := fmt.Fprintln(os.Stdout, line); return e }
func (p protocol) receive() (string, error) {
	ch := make(chan string, 1)
	go func() {
		b, e := p.r.ReadSlice('\n')
		if e != nil || p.r.Buffered() != 0 {
			ch <- ""
			return
		}
		ch <- string(b[:len(b)-1])
	}()
	select {
	case line := <-ch:
		if line != "" {
			return line, nil
		}
	case <-time.After(600 * time.Second):
	}
	return "", errors.New("CONTROL_PIPE_LOST")
}
func profileArgument(args []string) (string, error) {
	if len(args) != 3 || !strings.HasPrefix(args[2], "sha256:") || !planHash.MatchString(args[2][7:]) {
		return "", conflict
	}
	return args[2], nil
}

func run() error {
	profile, err := profileArgument(os.Args)
	if err != nil {
		return conflict
	}
	dsn, e := os.ReadFile("/run/control")
	if e != nil || len(dsn) > 4096 || len(strings.TrimSpace(string(dsn))) == 0 {
		return conflict
	}
	cfg, e := pgx.ParseConfig(strings.TrimSpace(string(dsn)))
	if e != nil {
		return conflict
	}
	cfg.ConnectTimeout = 5 * time.Second
	db := control{cfg, profile}
	if os.Args[1] == "probe" {
		cfg.RuntimeParams["default_transaction_read_only"] = "on"
		a, e := db.snapshot(context.Background())
		if e != nil {
			return e
		}
		if !a.usable() {
			return conflict
		}
		fmt.Println("POLLING", a.Revision, len(a.IDs), a.Active, a.Profile)
		return nil
	}
	id, revision, ok := strings.Cut(os.Args[1], ":")
	expected, e := strconv.ParseInt(revision, 10, 64)
	if !ok || e != nil || expected <= 0 || strconv.FormatInt(expected, 10) != revision || !regexp.MustCompile("^[0-9a-f]{64}$").MatchString(id) {
		return conflict
	}
	return barrierAt(db, protocol{bufio.NewReaderSize(os.Stdin, 64)}, id, func() { time.Sleep(time.Second) }, expected)
}
func main() {
	if e := run(); e != nil {
		code := e.Error()
		if !regexp.MustCompile("^[A-Z_]{1,80}$").MatchString(code) {
			code = "CONTROL_FAILED"
		}
		fmt.Fprintln(os.Stderr, code)
		os.Exit(1)
	}
}
