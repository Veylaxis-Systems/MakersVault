package presetconsent

import (
	"context"
	"time"

	"makersvault/slicer-bridge/internal/presetimport"
)

// transfer is internal dependency injection, never a server-supplied registry.
type transfer interface {
	Claim(context.Context) (presetimport.Status, error)
	Status(context.Context) (presetimport.Status, error)
	Submit(context.Context, []byte) (presetimport.Receipt, error)
	MatchingCode() string
	Close()
}

// NewImport constructs a separately consented transfer session without network,
// profile reads or native UI. Only Parse-produced protocol requests can supply
// remote authority. Download-origin trust does not bypass any local step.
func NewImport(ctx context.Context, request presetimport.Request) (*Session, error) {
	client, err := presetimport.New(ctx, request)
	if err != nil {
		return nil, Code("consent_configuration_invalid")
	}
	s, err := New(ctx, Config{Origin: request.Origin(), AdapterID: request.Adapter(), ExpiresAt: time.Now().Add(MaxLifetime)})
	if err != nil {
		client.Close()
		return nil, err
	}
	s.attachTransfer(client)
	return s, nil
}

// Call only before exposing the session/listener. Context cancellation interrupts
// remote HTTP; it never sends a cancellation command with wider server authority.
func (s *Session) attachTransfer(client transfer) {
	s.remote = client
	s.stage = "connect"
	context.AfterFunc(s.ctx, client.Close)
}

func (s *Session) restartStage() string {
	if s.remote == nil || s.paired {
		return "consent"
	}
	if s.claimed {
		return "pairing"
	}
	return "connect"
}

func (s *Session) remoteStatusValid(status presetimport.Status) bool {
	return status.AdapterID == s.adapter && status.Origin == s.origin && status.MatchingCode == s.remote.MatchingCode() &&
		status.ExpiresAt > time.Now().Unix() && status.ExpiresAt <= time.Now().Add(MaxLifetime).Unix()
}
