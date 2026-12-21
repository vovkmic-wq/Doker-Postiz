package main

import (
	"context"
	"news113/storage-scan/renewal"
	"os/signal"
	"syscall"
	"time"
)

func captureNative(v renewal.VMInput, rev int64, cp, uuid string, alive func() bool, stopped, stable, arm func() error, proof *writerProof) ([]byte, error) {
	root, stop := signal.NotifyContext(context.Background(), syscall.SIGTERM, syscall.SIGINT)
	defer stop()
	host, e := bindingHost()
	if e != nil {
		return nil, e
	}
	session, e := v.PrepareCapture(rev, livePolicy, host, uuid)
	if e != nil {
		return nil, e
	}
	pre, cancel := context.WithTimeout(root, 180*time.Second)
	defer cancel()
	var result []byte
	e = captureObserver(pre, host, func(observer func() error) error {
		guard := func() error {
			if err := pre.Err(); err != nil {
				return err
			}
			if !alive() {
				return busy
			}
			if err := observer(); err != nil {
				return err
			}
			if err := stable(); err != nil {
				return err
			}
			if _, err := pausedCaptureHold(checkpointRun, rev, false); err != nil {
				return err
			}
			return captureResources()
		}
		if err := guard(); err != nil {
			return err
		}
		if err := renewal.CheckCapturePressure(pre); err != nil {
			return err
		}
		if err := guard(); err != nil {
			return err
		}
		if err := pre.Err(); err != nil {
			return err
		}
		ctx, end := context.WithTimeout(root, 180*time.Second)
		defer end()
		return withCaptureArchive(cp, func(archiveCheck func() error) ([]byte, error) {
			check := func() error {
				if err := ctx.Err(); err != nil {
					return err
				}
				if !alive() {
					return busy
				}
				if err := observer(); err != nil {
					return err
				}
				return archiveCheck()
			}
			after := func() error {
				_, err := pausedCaptureHold(checkpointRun, rev, true)
				return err
			}
			if err := check(); err != nil {
				return nil, err
			}
			evidence, output, err := session.Run(ctx, check, stopped, after, func() error {
				if err := renewal.CheckCapturePressure(ctx); err != nil {
					return err
				}
				if err := arm(); err != nil {
					return err
				}
				proof.attempted = true
				return nil
			})
			proof.recovered = session.VerifiedRecovery()
			if err != nil {
				return nil, err
			}
			if err = check(); err != nil {
				return nil, err
			}
			result = output
			return evidence, nil
		})
	})
	if e != nil {
		return nil, e
	}
	if root.Err() != nil {
		return nil, root.Err()
	}
	return result, nil
}
