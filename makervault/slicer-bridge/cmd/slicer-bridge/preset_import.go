package main

import (
	"context"
	"errors"
	"io"
	"net/url"
	"strings"

	"makersvault/slicer-bridge/internal/presetconsent"
	"makersvault/slicer-bridge/internal/presetimport"
	"makersvault/slicer-bridge/internal/presetui"
	"makersvault/slicer-bridge/internal/presetworker"
)

// Only exact private self-worker arguments dispatch. The installed URL handlers
// pass a single URI, not worker frames. Extra arguments fail before any I/O.
func dispatchPresetHelper(args []string, input io.Reader, output io.Writer) (bool, int) {
	if len(args) == 0 {
		return false, 0
	}
	if args[0] != presetworker.Argument && args[0] != presetui.Argument {
		return false, 0
	}
	if len(args) != 1 {
		return true, 2
	}
	if args[0] == presetworker.Argument {
		return true, presetworker.Serve(input, output)
	}
	return true, presetui.Serve(input, output)
}

// Classify only; Parse remains the sole authority for endpoint/adapter/capability.
// Case/space variants enter strict validation instead of legacy file-open logic.
func presetImportAction(raw string) bool {
	u, err := url.Parse(strings.TrimSpace(raw))
	return err == nil && strings.EqualFold(u.Scheme, generalScheme) && strings.EqualFold(u.Host, "import-presets")
}

type presetImportOwner interface {
	OpenBrowser(context.Context) error
	Done() <-chan struct{}
	Close()
}
type presetImportFactory func(context.Context, presetimport.Request) (presetImportOwner, error)

func newPresetImportOwner(ctx context.Context, request presetimport.Request) (presetImportOwner, error) {
	session, err := presetconsent.NewImport(ctx, request)
	if err != nil {
		return nil, err
	}
	host, err := presetconsent.StartLocal(ctx, session)
	if err != nil {
		session.Close()
		return nil, err
	}
	return host, nil
}

// The listener/session owns expiry, local revocation and its private helpers.
// Even successful metadata submission only stages a review in the vault; it
// never commits presets. Keep the local result page alive until cancel/expiry.
func runPresetImport(ctx context.Context, raw string, makeOwner presetImportFactory) error {
	request, err := presetimport.Parse(raw)
	if err != nil {
		return errors.New("preset_import_url_invalid")
	}
	if ctx == nil || ctx.Err() != nil {
		return errors.New("preset_import_cancelled")
	}
	ownerCtx, cancel := context.WithTimeout(ctx, presetconsent.MaxLifetime)
	defer cancel()
	owner, err := makeOwner(ownerCtx, request)
	if err != nil {
		if errors.Is(err, presetconsent.Code("source_platform_unsupported")) {
			return errors.New("preset_import_platform_unsupported")
		}
		return errors.New("preset_import_unavailable")
	}
	defer owner.Close()
	if err := owner.OpenBrowser(ownerCtx); err != nil {
		return errors.New("preset_import_browser_unavailable")
	}
	select {
	case <-owner.Done():
		return nil
	case <-ownerCtx.Done():
		return nil
	}
}
