package main

import (
	"errors"
	"mime"
	"net/http"
	"net/url"
	"strconv"
	"strings"
)

const generatedPlateRole = "generated_plate"
const maxGeneratedPlateBytes = 256 * 1024 * 1024

func plateAdapter(id string) bool { return id == "bambu" || id == "orca" || id == "prusa" }

func plateDigest(value string) bool {
	if len(value) != 64 {
		return false
	}
	for _, c := range value {
		if !(c >= '0' && c <= '9') && !(c >= 'a' && c <= 'f') {
			return false
		}
	}
	return true
}

// This is an additive role, not a new custom-adapter schema. Older bridges reject
// the unknown role; legacy asset handoffs keep their existing protocol.
func parseGeneratedPlate(parsed *url.URL, request *ProtocolRequest) error {
	query, err := url.ParseQuery(parsed.RawQuery)
	if err != nil || parsed.User != nil || parsed.Host != "open" || parsed.Path != "" || parsed.Fragment != "" || parsed.Opaque != "" {
		return errors.New("invalid generated plate protocol URL")
	}
	fields := []string{"redeem", "grant", "filename", "adapter", "role", "sha256", "size", "artifact"}
	if len(query) != len(fields) {
		return errors.New("unexpected generated plate fields")
	}
	for _, key := range fields {
		if len(query[key]) != 1 || query.Get(key) == "" || query.Get(key) != strings.TrimSpace(query.Get(key)) {
			return errors.New("missing or ambiguous generated plate field")
		}
	}
	request.ExpectedSize, err = strconv.ParseInt(query.Get("size"), 10, 64)
	if err != nil || strconv.FormatInt(request.ExpectedSize, 10) != query.Get("size") {
		return errors.New("invalid generated plate size")
	}
	request.ExpectedSHA, request.ArtifactID = query.Get("sha256"), query.Get("artifact")
	if query.Get("filename") != request.Filename || query.Get("adapter") != request.AppID || query.Get("role") != generatedPlateRole {
		return errors.New("invalid generated plate identity")
	}
	return validateGeneratedPlate(*request)
}

func validateGeneratedPlate(request ProtocolRequest) error {
	if request.Tool != "open" || request.ContentRole != generatedPlateRole || !plateAdapter(request.AppID) ||
		!plateDigest(request.ExpectedSHA) || !plateDigest(request.ArtifactID) || request.ExpectedSize < 1 || request.ExpectedSize > maxGeneratedPlateBytes ||
		request.Filename != "plate-"+request.ArtifactID+".3mf" {
		return errors.New("invalid exact generated plate identity, size or adapter")
	}
	parsed, err := url.Parse(request.RedeemURL)
	if err != nil || !strings.HasSuffix(parsed.Path, "/plates/handoff/redeem") {
		return errors.New("generated plate requires its scoped redemption route")
	}
	_, _, err = validateRedemptionURL(request.RedeemURL)
	return err
}

func validatePlateResponse(request ProtocolRequest, response *http.Response) error {
	for _, name := range []string{"Content-Type", "Content-Disposition", "X-MakersVault-Content-SHA256", "X-MakersVault-Plate-Identity"} {
		if len(response.Header.Values(name)) != 1 {
			return errors.New("missing or ambiguous generated plate response metadata")
		}
	}
	kind, params, err := mime.ParseMediaType(response.Header.Get("Content-Disposition"))
	if err != nil || kind != "attachment" || len(params) != 1 || params["filename"] != request.Filename ||
		response.Header.Get("Content-Type") != "model/3mf" || response.ContentLength != request.ExpectedSize ||
		response.Header.Get("X-MakersVault-Content-SHA256") != request.ExpectedSHA ||
		response.Header.Get("X-MakersVault-Plate-Identity") != request.ArtifactID {
		return errors.New("generated plate response differs from its exact grant")
	}
	return nil
}
