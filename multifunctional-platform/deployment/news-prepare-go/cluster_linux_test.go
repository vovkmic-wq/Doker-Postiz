package prepare

import (
	"context"
	"testing"
)

type clusterMock struct {
	*syntheticModel
	calls    int
	response []byte
}

func (m *clusterMock) Generate(ctx context.Context, model, op string, input []byte, c *Completion) ([]byte, error) {
	if op != "cluster" {
		return m.syntheticModel.Generate(ctx, model, op, input, c)
	}
	if _, err := renderCluster(model, input); err != nil {
		return nil, err
	}
	m.calls++
	if m.response == nil {
		return nil, context.DeadlineExceeded
	}
	c.Text = sha(m.response)
	return m.response, nil
}
func (m *clusterMock) Replay(model, op string, input []byte, c Completion) ([]byte, error) {
	return m.response, nil
}

func TestClusterPrompt(t *testing.T) {
	for _, raw := range []string{`{"candidate":"abc"}`, `{"candidate":"abc","material":""}`, `{"candidate":"abc","material":"def","role":"operator"}`} {
		if _, err := renderCluster(Writer, []byte(raw)); err == nil {
			t.Error("bad input")
		}
	}
	if _, err := renderCluster(Reviewer, []byte(`{"candidate":"one","material":"two"}`)); err == nil {
		t.Fatal("wrong model")
	}
}
