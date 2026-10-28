package presetconsent

import (
	"context"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"os"
	"sync/atomic"
	"time"

	"makersvault/slicer-bridge/internal/presetworker"
)

// Test executable only. Both local readers and remote authority are synthetic.
// Commands/readiness use private pipes, never extra HTTP control endpoints.
func serveTransferBrowserFixture(adapter string) int {
	var calls atomic.Int32
	cfg := config()
	cfg.AdapterID, cfg.ExpiresAt = adapter, time.Now().Add(time.Minute)
	runner := fakeBackend(&calls)
	if adapter != "bambu" {
		cfg.CustomRoot = syntheticRoot()
		var requests []presetworker.Request
		runner = adapterBackend(adapter, &requests)
		original := runner.run
		runner.run = func(ctx context.Context, req presetworker.Request) (presetworker.Response, error) {
			calls.Add(1)
			return original(ctx, req)
		}
	}
	s, err := newSession(context.Background(), cfg, runner)
	if err != nil {
		return 1
	}
	f := &transferFixture{state: "claimed", adapter: adapter, expires: cfg.ExpiresAt.Unix(), closed: make(chan struct{})}
	s.attachTransfer(f)
	h, err := StartLocal(context.Background(), s)
	if err != nil {
		s.Close()
		return 1
	}
	defer h.Close()
	encoder := json.NewEncoder(os.Stdout)
	if encoder.Encode(struct{ Kind, URL string }{"ready", h.URL()}) != nil {
		return 1
	}
	done := make(chan int, 1)
	go func() {
		decoder := json.NewDecoder(os.Stdin)
		for {
			var command string
			if decoder.Decode(&command) != nil {
				done <- 0
				return
			}
			if command == "stop" {
				done <- 0
				return
			}
			f.mu.Lock()
			switch command {
			case "approve":
				f.state = "approved"
			case "revoke":
				f.state = "cancelled"
			case "snapshot":
			default:
				f.mu.Unlock()
				done <- 1
				return
			}
			digest := ""
			if len(f.sent) > 0 {
				sum := sha256.Sum256(f.sent)
				digest = hex.EncodeToString(sum[:])
			}
			claims, statuses, submits := f.claims, f.statuses, f.submits
			f.mu.Unlock()
			if encoder.Encode(struct {
				Kind, Stage, Digest       string
				Reads                     int32
				Claims, Statuses, Submits int
			}{"snapshot", s.View().Stage, digest, calls.Load(), claims, statuses, submits}) != nil {
				done <- 1
				return
			}
		}
	}()
	code := 0
	select {
	case code = <-done:
	case <-h.Done():
		_ = os.Stdin.Close()
		code = <-done
	}
	h.Close()
	if encoder.Encode(struct{ Kind string }{"closed"}) != nil {
		return 1
	}
	return code
}
