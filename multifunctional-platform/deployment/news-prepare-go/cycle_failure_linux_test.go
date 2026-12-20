package prepare

import (
	"context"
	"errors"
	"fmt"
	"testing"
)

func TestCycleFailureRedactsDetails(t *testing.T) {
	for e, want := range map[error]string{
		fmt.Errorf("private: %w", ErrAdmission): "STORAGE_ADMISSION_RECHECK_FAILED",
		Lost:                                    "EDITORIAL_LEADERSHIP_LOST",
		context.DeadlineExceeded:                "NEWS_PREPARE_TIMEOUT",
		errors.New("private"):                   "NEWS_PREPARE_UNCLASSIFIED",
	} {
		if got := cycleFailure(e); got != want {
			t.Errorf("unexpected diagnostic code %q", got)
		}
	}
}
