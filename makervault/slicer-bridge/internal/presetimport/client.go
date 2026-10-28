package presetimport

import (
	"bytes"
	"context"
	"crypto/rand"
	"crypto/sha256"
	"crypto/tls"
	"encoding/hex"
	"encoding/json"
	"io"
	"mime"
	"net"
	"net/http"
	"strings"
	"sync"
	"time"

	"makersvault/slicer-bridge/internal/printerpreset"
)

const MaxLifetime = 5 * time.Minute
const MaxSubmissionBytes = 2 << 20
const maxResponseBytes = 16 << 10

type Status struct {
	ID           string `json:"id"`
	State        string `json:"state"`
	AdapterID    string `json:"adapter_id"`
	Origin       string `json:"origin"`
	ExpiresAt    int64  `json:"expires_at"`
	MatchingCode string `json:"matching_code"`
}
type Receipt struct {
	ID            string `json:"id"`
	State         string `json:"state"`
	PreviewDigest string `json:"preview_digest"`
}

// Client is a single short-lived operation. New performs no network request and
// grants no local read/transfer consent. Its owner must obtain separate explicit
// local approval and recheck revocation before Claim and Submit. It never polls,
// commits or enumerates the vault, and has no API for cookies or download grants.
type Client struct {
	mu                            sync.Mutex
	request                       Request
	verifier, challenge, matching string
	client                        *http.Client
	transport                     *http.Transport
	ctx                           context.Context
	cancel                        context.CancelFunc
	expires                       int64
	submission                    []byte
}

func New(ctx context.Context, request Request) (*Client, error) {
	if ctx == nil || ctx.Err() != nil || !secret.MatchString(request.capability) || !uuid.MatchString(request.id) {
		return nil, Code("preset_import_configuration_invalid")
	}
	// All endpoint authority originates in Parse; zero/hand-built requests cannot
	// add another operation or origin, even from package-local tests.
	q := requestURL(request)
	parsed, err := Parse(q)
	if err != nil || parsed != request {
		return nil, Code("preset_import_configuration_invalid")
	}
	var entropy [32]byte
	_, _ = rand.Read(entropy[:])
	verifier := hex.EncodeToString(entropy[:])
	digest := sha256.Sum256([]byte(verifier))
	challenge := hex.EncodeToString(digest[:])
	code := sha256.Sum256([]byte(request.id + "\x00" + challenge))
	short := strings.ToUpper(hex.EncodeToString(code[:])[:12])
	transport := &http.Transport{Proxy: nil, DialContext: (&net.Dialer{Timeout: 5 * time.Second, KeepAlive: 15 * time.Second}).DialContext,
		TLSClientConfig: &tls.Config{MinVersion: tls.VersionTLS12}, TLSHandshakeTimeout: 5 * time.Second, ResponseHeaderTimeout: 10 * time.Second,
		MaxResponseHeaderBytes: 16 << 10, MaxConnsPerHost: 1, MaxIdleConns: 1, IdleConnTimeout: 15 * time.Second, DisableCompression: true}
	client := &http.Client{Timeout: 15 * time.Second, Transport: transport, CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }}
	ctx, cancel := context.WithTimeout(ctx, MaxLifetime)
	return &Client{request: request, verifier: verifier, challenge: challenge, matching: short[:4] + "-" + short[4:8] + "-" + short[8:], client: client, transport: transport, ctx: ctx, cancel: cancel}, nil
}

// Close interrupts in-flight HTTP before waiting for the serialized operation.
func (c *Client) Close() {
	c.cancel()
	c.mu.Lock()
	defer c.mu.Unlock()
	c.transport.CloseIdleConnections()
	c.verifier = ""
	c.submission = nil
}
func (c *Client) MatchingCode() string { return c.matching }

func (c *Client) Claim(ctx context.Context) (Status, error) {
	c.mu.Lock()
	defer c.mu.Unlock()
	body, _ := json.Marshal(struct {
		SchemaVersion int    `json:"schema_version"`
		AdapterID     string `json:"adapter_id"`
		Challenge     string `json:"challenge"`
	}{1, c.request.adapter, c.challenge})
	var status Status
	if err := c.exchange(ctx, http.MethodPost, "claim", body, false, &status); err != nil {
		return Status{}, err
	}
	if status.State != "claimed" || !c.validStatus(status) {
		return Status{}, Code("preset_import_response_invalid")
	}
	c.expires = status.ExpiresAt
	return status, nil
}

func (c *Client) Status(ctx context.Context) (Status, error) {
	c.mu.Lock()
	defer c.mu.Unlock()
	return c.status(ctx)
}
func (c *Client) status(ctx context.Context) (Status, error) {
	if c.expires == 0 {
		return Status{}, Code("preset_import_not_claimed")
	}
	var status Status
	if err := c.exchange(ctx, http.MethodGet, "bridge-status", nil, true, &status); err != nil {
		return Status{}, err
	}
	if !c.validStatus(status) {
		return Status{}, Code("preset_import_response_invalid")
	}
	return status, nil
}

// Submit wraps the exact locally reviewed bytes, without re-reading profiles or
// changing candidate values. It checks scoped approval immediately before each
// attempt. A retry must use identical bytes; this does not perform browser commit.
func (c *Client) Submit(ctx context.Context, reviewed []byte) (Receipt, error) {
	c.mu.Lock()
	defer c.mu.Unlock()
	if len(reviewed) == 0 || len(reviewed) > MaxSubmissionBytes-32 {
		return Receipt{}, Code("preset_import_submission_invalid")
	}
	var candidates []printerpreset.Candidate
	if decode(reviewed, &candidates) != nil || len(candidates) < 1 || len(candidates) > 100 {
		return Receipt{}, Code("preset_import_submission_invalid")
	}
	for _, candidate := range candidates {
		if candidate.AdapterID != c.request.adapter {
			return Receipt{}, Code("preset_import_submission_invalid")
		}
	}
	if c.submission != nil && !bytes.Equal(c.submission, reviewed) {
		return Receipt{}, Code("preset_import_replay_mismatch")
	}
	status, err := c.status(ctx)
	if err != nil {
		return Receipt{}, err
	}
	if status.State != "approved" && status.State != "staged" && status.State != "committed" {
		return Receipt{}, Code("preset_import_not_approved")
	}
	if status.State != "approved" && c.submission == nil {
		return Receipt{}, Code("preset_import_replay_mismatch")
	}
	if c.submission == nil {
		c.submission = append([]byte(nil), reviewed...)
	}
	body := append([]byte(`{"schema_version":1,"presets":`), reviewed...)
	body = append(body, '}')
	var receipt Receipt
	if err := c.exchange(ctx, http.MethodPost, "submit", body, true, &receipt); err != nil {
		return Receipt{}, err
	}
	if receipt.ID != c.request.id || (receipt.State != "staged" && receipt.State != "committed") || !secret.MatchString(receipt.PreviewDigest) {
		return Receipt{}, Code("preset_import_response_invalid")
	}
	return receipt, nil
}

func (c *Client) validStatus(s Status) bool {
	if s.ID != c.request.id || s.AdapterID != c.request.adapter || s.Origin != c.request.origin || s.MatchingCode != c.matching || s.ExpiresAt <= time.Now().Unix() || s.ExpiresAt > time.Now().Add(MaxLifetime).Unix() || (c.expires != 0 && s.ExpiresAt != c.expires) {
		return false
	}
	switch s.State {
	case "claimed", "approved", "staged", "committed", "cancelled":
		return true
	}
	return false
}

func (c *Client) exchange(ctx context.Context, method, operation string, body []byte, verifier bool, result any) error {
	if ctx == nil || ctx.Err() != nil || c.ctx.Err() != nil || (c.expires != 0 && c.expires <= time.Now().Unix()) {
		return Code("preset_import_closed")
	}
	work, cancel := context.WithTimeout(c.ctx, 15*time.Second)
	defer cancel()
	stop := context.AfterFunc(ctx, cancel)
	defer stop()
	req, err := http.NewRequestWithContext(work, method, c.request.endpoint+"/"+operation, bytes.NewReader(body))
	if err != nil {
		return Code("preset_import_request_invalid")
	}
	req.Header.Set("Authorization", "Bearer "+c.request.capability)
	req.Header.Set("X-MakersVault-Origin", c.request.origin)
	if verifier {
		req.Header.Set("X-MakersVault-Verifier", c.verifier)
	}
	req.Header.Set("Accept", "application/json")
	req.Header.Set("User-Agent", "MakersVault-Bridge/5.1")
	if body != nil {
		req.Header.Set("Content-Type", "application/json")
	}
	response, err := c.client.Do(req)
	if err != nil {
		return Code("preset_import_transport_failed")
	}
	defer response.Body.Close()
	if response.StatusCode != http.StatusOK {
		return Code("preset_import_request_refused")
	}
	media, _, err := mime.ParseMediaType(response.Header.Get("Content-Type"))
	if err != nil || media != "application/json" || response.Header.Get("Content-Encoding") != "" {
		return Code("preset_import_response_invalid")
	}
	data, err := io.ReadAll(io.LimitReader(response.Body, maxResponseBytes+1))
	if err != nil || len(data) > maxResponseBytes {
		return Code("preset_import_response_invalid")
	}
	if decode(data, result) != nil {
		return Code("preset_import_response_invalid")
	}
	if work.Err() != nil || ctx.Err() != nil {
		return Code("preset_import_closed")
	}
	return nil
}
