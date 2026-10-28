package presetworker

import (
	"context"
	"encoding/hex"
	"strings"

	"makersvault/slicer-bridge/internal/presetfiles"
	"makersvault/slicer-bridge/internal/printerpreset"
)

func validateAdapterRequest(req wireRequest) bool {
	if req.Version != 1 || (req.AdapterID != "orca" && req.AdapterID != "prusa") || !boundedText(req.Root, 4096, false) || len(req.Inputs) != 0 {
		return false
	}
	if req.Operation == "adapter-bundles" {
		return req.Bundle == "" && req.Account == "" && len(req.Picks) == 0
	}
	if !presetfiles.ValidAdapterBundle(req.AdapterID, req.Bundle) || !presetfiles.ValidAdapterAccount(req.AdapterID, req.Account) {
		return false
	}
	switch req.Operation {
	case "adapter-discover":
		return len(req.Picks) == 0
	case "adapter-select":
		return len(req.Picks) > 0 && presetfiles.ValidSelections(req.Picks, MaxSelected)
	default:
		return false
	}
}

func decodeAdapterResponse(result envelope, request wireRequest) (Response, error) {
	bad := func() (Response, error) { return Response{}, Code("worker_response_invalid") }
	r := result.Response
	if !validateAdapterRequest(request) || len(result.Locations) != 0 || r.Accounts != nil || r.Discovery != nil || r.Location != nil || r.Manifest != nil {
		return bad()
	}
	switch request.Operation {
	case "adapter-bundles":
		if r.AdapterDiscovery != nil || len(r.Candidates) != 0 || len(r.Names) > presetfiles.MaxEntries {
			return bad()
		}
		seen := map[string]bool{}
		for i, name := range r.Names {
			folded := strings.ToLower(name)
			if !presetfiles.ValidAdapterBundle(request.AdapterID, name) || seen[folded] || (i > 0 && name <= r.Names[i-1]) {
				return bad()
			}
			seen[folded] = true
		}
	case "adapter-discover":
		if len(r.Names) != 0 || len(r.Candidates) != 0 || r.AdapterDiscovery == nil || !r.AdapterDiscovery.Validate(request.AdapterID, request.Account != "") {
			return bad()
		}
	case "adapter-select":
		if len(r.Names) != 0 || r.AdapterDiscovery != nil || len(r.Candidates) != len(request.Picks) {
			return bad()
		}
		for i, c := range r.Candidates {
			digest, err := hex.DecodeString(c.Fingerprint)
			if err != nil || len(digest) != 32 || c.AdapterID != request.AdapterID || c.ParserVersion != request.AdapterID+"-projection-1" || c.SchemaVersion != 1 ||
				c.Source.Name != request.Picks[i].Name || c.Source.Kind != request.Picks[i].Kind || c.Source.ApplicationVersion != "" || (c.Source.Kind == printerpreset.User && request.Account == "") {
				return bad()
			}
		}
	default:
		return bad()
	}
	return r, nil
}

func serveAdapter(ctx context.Context, request wireRequest) (Response, error) {
	var response Response
	var err error
	source := presetfiles.AdapterSource{AdapterID: request.AdapterID, Root: request.Root, Bundle: request.Bundle, Account: request.Account}
	switch request.Operation {
	case "adapter-bundles":
		response.Names, err = presetfiles.ListAdapterBundles(ctx, request.AdapterID, request.Root)
	case "adapter-discover":
		response.AdapterDiscovery, err = presetfiles.DiscoverAdapter(ctx, source)
	case "adapter-select":
		response.Candidates, err = presetfiles.SelectAdapter(ctx, source, request.Picks)
	default:
		err = Code("worker_request_invalid")
	}
	return response, err
}
