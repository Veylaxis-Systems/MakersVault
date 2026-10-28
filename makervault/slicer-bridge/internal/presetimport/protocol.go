// Package presetimport implements the separately scoped preset transfer. It has
// no filesystem discovery, UI, session-cookie access or production-main dispatch.
package presetimport

import (
	"net"
	"net/url"
	"regexp"
	"strconv"
	"strings"
)

type Code string

func (c Code) Error() string { return string(c) }

var uuid = regexp.MustCompile(`^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$`)
var secret = regexp.MustCompile(`^[0-9a-f]{64}$`)

// Request is immutable outside this package. Never log protocol URLs or values.
// JSON cannot serialize its capability or endpoint into a browser response.
type Request struct{ endpoint, origin, id, adapter, capability string }

func (r Request) Origin() string  { return r.origin }
func (r Request) Adapter() string { return r.adapter }

func Parse(raw string) (Request, error) {
	bad := func() (Request, error) { return Request{}, Code("preset_import_url_invalid") }
	if len(raw) > 8192 || strings.TrimSpace(raw) != raw {
		return bad()
	}
	u, err := url.Parse(raw)
	if err != nil || u.Scheme != "makersvault-open" || u.Host != "import-presets" || u.User != nil || u.Path != "" || u.RawPath != "" || u.Opaque != "" || u.Fragment != "" || strings.Contains(raw, "#") {
		return bad()
	}
	q, err := url.ParseQuery(u.RawQuery)
	if err != nil || len(q) != 4 {
		return bad()
	}
	for _, key := range []string{"v", "endpoint", "adapter", "capability"} {
		if len(q[key]) != 1 {
			return bad()
		}
	}
	adapter, capability := q.Get("adapter"), q.Get("capability")
	if q.Get("v") != "1" || (adapter != "bambu" && adapter != "orca" && adapter != "prusa") || !secret.MatchString(capability) {
		return bad()
	}
	endpoint := q.Get("endpoint")
	if len(endpoint) > 2048 {
		return bad()
	}
	e, err := url.Parse(endpoint)
	if err != nil || e.Scheme != "https" || e.Host == "" || e.User != nil || e.Opaque != "" || e.RawPath != "" || e.RawQuery != "" || e.ForceQuery || e.Fragment != "" || strings.Contains(endpoint, "#") || e.String() != endpoint {
		return bad()
	}
	const prefix = "/api/preset-imports/"
	if !strings.HasPrefix(e.Path, prefix) {
		return bad()
	}
	id := strings.TrimPrefix(e.Path, prefix)
	if !uuid.MatchString(id) {
		return bad()
	}
	host := e.Hostname()
	if host == "" || strings.ToLower(host) != host || strings.HasSuffix(host, ".") || strings.HasSuffix(e.Host, ":") {
		return bad()
	}
	for _, c := range host {
		if c > 127 || c <= 32 {
			return bad()
		}
	}
	port := e.Port()
	if port != "" {
		n, err := strconv.Atoi(port)
		if err != nil || n < 1 || n > 65535 || strconv.Itoa(n) != port || n == 443 {
			return bad()
		}
	}
	canonical := host
	if strings.Contains(host, ":") {
		if net.ParseIP(host) == nil {
			return bad()
		}
		canonical = "[" + host + "]"
	}
	if port != "" {
		canonical = net.JoinHostPort(host, port)
	}
	if e.Host != canonical {
		return bad()
	}
	return Request{endpoint: endpoint, origin: "https://" + canonical, id: id, adapter: adapter, capability: capability}, nil
}
