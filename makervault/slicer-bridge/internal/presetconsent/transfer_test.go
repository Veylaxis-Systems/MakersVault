package presetconsent

import (
	"context"
	"errors"
	"strings"
	"sync"
	"sync/atomic"
	"testing"
	"time"

	"makersvault/slicer-bridge/internal/presetimport"
)

type transferFixture struct {
	mu                        sync.Mutex
	state, adapter            string
	expires                   int64
	claims, statuses, submits int
	sent                      []byte
	closed                    chan struct{}
	once                      sync.Once
	started, release          chan struct{}
}

func (f *transferFixture) MatchingCode() string { return "1234-5678-9ABC" }
func (f *transferFixture) result() presetimport.Status {
	return presetimport.Status{ID: "fixture-request", State: f.state, AdapterID: f.adapter, Origin: "https://vault.example", ExpiresAt: f.expires, MatchingCode: f.MatchingCode()}
}
func (f *transferFixture) Claim(context.Context) (presetimport.Status, error) {
	f.mu.Lock()
	defer f.mu.Unlock()
	f.claims++
	return f.result(), nil
}
func (f *transferFixture) Status(context.Context) (presetimport.Status, error) {
	f.mu.Lock()
	defer f.mu.Unlock()
	f.statuses++
	return f.result(), nil
}
func (f *transferFixture) Submit(ctx context.Context, b []byte) (presetimport.Receipt, error) {
	if f.started != nil {
		close(f.started)
		select {
		case <-f.release:
		case <-ctx.Done():
			return presetimport.Receipt{}, ctx.Err()
		}
	}
	f.mu.Lock()
	defer f.mu.Unlock()
	f.submits++
	if f.state != "approved" {
		return presetimport.Receipt{}, errors.New("PRIVATE_REMOTE_DIAGNOSTIC")
	}
	f.sent = append([]byte(nil), b...)
	f.state = "staged"
	return presetimport.Receipt{ID: "fixture-request", State: "staged", PreviewDigest: strings.Repeat("a", 64)}, nil
}
func (f *transferFixture) Close() { f.once.Do(func() { close(f.closed) }) }
func transferSession(t *testing.T) (*Session, *transferFixture, *atomic.Int32) {
	t.Helper()
	calls := new(atomic.Int32)
	s := fixtureSession(t, fakeBackend(calls))
	f := &transferFixture{state: "claimed", adapter: "bambu", expires: time.Now().Add(time.Minute).Unix(), closed: make(chan struct{})}
	s.attachTransfer(f)
	return s, f, calls
}
func authorizeTransfer(t *testing.T, s *Session, f *transferFixture) {
	t.Helper()
	act(t, s, "connect")
	f.mu.Lock()
	f.state = "approved"
	f.mu.Unlock()
	act(t, s, "check-approval")
}
func TestTransferConsentRequiresBothApprovalsAndExactReview(t *testing.T) {
	s, f, calls := transferSession(t)
	h, err := NewLocalHandler(s, "127.0.0.1:43123")
	if err != nil {
		t.Fatal(err)
	}
	w := serve(h, pageRequest(h, "GET", nil))
	if w.Code != 200 || f.claims != 0 || calls.Load() != 0 || !strings.Contains(w.Body.String(), "Connect to this vault") || s.View().CanPick {
		t.Fatal("unapproved request did work")
	}
	if err := s.Apply(context.Background(), Action{Revision: s.View().Revision, Decision: "allow"}); err == nil {
		t.Fatal("reading preceded operation consent")
	}
	act(t, s, "connect")
	v := s.View()
	if v.Stage != "pairing" || v.MatchingCode != f.MatchingCode() || calls.Load() != 0 {
		t.Fatal("claim read local sources")
	}
	act(t, s, "check-approval")
	if s.View().Stage != "pairing" || s.View().Warning == "" {
		t.Fatal("unapproved workstation proceeded")
	}
	f.mu.Lock()
	f.state = "approved"
	f.mu.Unlock()
	act(t, s, "check-approval")
	toReview(t, s)
	v = s.View()
	if f.submits != 0 || v.Stage != "review" {
		t.Fatal("metadata sent before review")
	}
	if data, err := s.TakeApproved(); data != nil || err == nil {
		t.Fatal("remote flow bypassed scoped submission")
	}
	w = serve(h, pageRequest(h, "GET", nil))
	if !strings.Contains(w.Body.String(), "Send reviewed metadata") {
		t.Fatal("transfer scope hidden")
	}
	if err := s.Apply(context.Background(), Action{Revision: v.Revision, Decision: "approve", Digest: v.Digest}); err != nil {
		t.Fatal(err)
	}
	if s.View().Stage != "submitted" || s.View().Preview != "" || string(f.sent) != v.Preview || f.submits != 1 {
		t.Fatal("different bytes submitted or retained")
	}
	if err := s.Apply(context.Background(), Action{Revision: s.View().Revision, Decision: "restart"}); err == nil {
		t.Fatal("submitted operation restarted")
	}
	w = serve(h, pageRequest(h, "GET", nil))
	if !strings.Contains(w.Body.String(), "Nothing was committed") || strings.Contains(w.Body.String(), "Start over") {
		t.Fatal("staging misrepresented as save")
	}
}
func TestTransferConsentRevocationAndUncertainResultStayRedacted(t *testing.T) {
	s, f, _ := transferSession(t)
	authorizeTransfer(t, s, f)
	toReview(t, s)
	f.mu.Lock()
	f.state = "cancelled"
	f.mu.Unlock()
	v := s.View()
	if err := s.Apply(context.Background(), Action{Revision: v.Revision, Decision: "approve", Digest: v.Digest}); err != Code("consent_source_failed") {
		t.Fatal(err)
	}
	v = s.View()
	if v.Stage != "failed" || v.Preview != "" || strings.Contains(v.Warning, "PRIVATE") || !strings.Contains(v.Warning, "Check your MakersVault tab") || len(f.sent) != 0 {
		t.Fatal("failed transfer leaked or claimed certainty")
	}
}
func TestTransferConsentCloseInterruptsInflightWithoutLateSuccess(t *testing.T) {
	s, f, _ := transferSession(t)
	authorizeTransfer(t, s, f)
	toReview(t, s)
	f.started, f.release = make(chan struct{}), make(chan struct{})
	v := s.View()
	done := make(chan error, 1)
	go func() {
		done <- s.Apply(context.Background(), Action{Revision: v.Revision, Decision: "approve", Digest: v.Digest})
	}()
	<-f.started
	s.Close()
	close(f.release)
	if err := <-done; err != Code("consent_closed") {
		t.Fatal(err)
	}
	select {
	case <-f.closed:
	case <-time.After(time.Second):
		t.Fatal("remote client not closed")
	}
	if s.View().Stage != "cancelled" || s.View().Preview != "" {
		t.Fatal("late transfer revived session")
	}
}
func TestTransferRestartPreservesScopeWithoutBypassingPairing(t *testing.T) {
	s, f, calls := transferSession(t)
	act(t, s, "restart")
	if s.View().Stage != "connect" {
		t.Fatal("restart bypassed claim")
	}
	act(t, s, "connect")
	act(t, s, "restart")
	if s.View().Stage != "pairing" || f.claims != 1 || calls.Load() != 0 {
		t.Fatal("restart bypassed approval")
	}
	f.mu.Lock()
	f.adapter = "prusa"
	f.mu.Unlock()
	if err := s.Apply(context.Background(), Action{Revision: s.View().Revision, Decision: "check-approval"}); err != Code("consent_source_failed") {
		t.Fatal("wrong scope accepted", err)
	}
}
