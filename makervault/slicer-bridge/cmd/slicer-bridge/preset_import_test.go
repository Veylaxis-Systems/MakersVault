package main

import (
	"bytes"
	"context"
	"errors"
	"io"
	"net/url"
	"strings"
	"testing"
	"time"

	"makersvault/slicer-bridge/internal/presetconsent"
	"makersvault/slicer-bridge/internal/presetimport"
	"makersvault/slicer-bridge/internal/presetui"
	"makersvault/slicer-bridge/internal/presetworker"
)

func importURL(adapter string) string {
	return "makersvault-open://import-presets?" + url.Values{"v": {"1"}, "endpoint": {"https://vault.example/api/preset-imports/12345678-1234-1234-1234-123456789abc"}, "adapter": {adapter}, "capability": {strings.Repeat("a", 64)}}.Encode()
}

func TestPresetImportDispatchIsSeparateAndStrict(t *testing.T) {
	for _, adapter := range []string{"bambu", "orca", "prusa"} {
		if !presetImportAction(importURL(adapter)) {
			t.Fatal("import not classified")
		}
	}
	for _, raw := range []string{"makersvault-open://open?v=1", "makersvault-slicer://open", presetworker.Argument, "https://vault.example/import-presets"} {
		if presetImportAction(raw) {
			t.Fatal("other action classified as preset import")
		}
	}
	for _, raw := range []string{importURL("unknown"), " " + importURL("bambu"), importURL("bambu") + "&extra=1", strings.Replace(importURL("bambu"), "https%3A", "http%3A", 1)} {
		called := false
		err := runPresetImport(context.Background(), raw, func(context.Context, presetimport.Request) (presetImportOwner, error) { called = true; return nil, nil })
		if called || err == nil || err.Error() != "preset_import_url_invalid" {
			t.Fatal("invalid authority reached owner")
		}
	}
}

type importOwnerFixture struct {
	done   chan struct{}
	open   func(context.Context) error
	closed int
}

func (f *importOwnerFixture) OpenBrowser(ctx context.Context) error { return f.open(ctx) }
func (f *importOwnerFixture) Done() <-chan struct{}                 { return f.done }
func (f *importOwnerFixture) Close()                                { f.closed++ }

func TestPresetImportOwnerLifecycleAndAdapterBinding(t *testing.T) {
	for _, adapter := range []string{"bambu", "orca", "prusa"} {
		t.Run(adapter, func(t *testing.T) {
			ctx, cancel := context.WithCancel(context.Background())
			defer cancel()
			f := &importOwnerFixture{done: make(chan struct{})}
			f.open = func(owner context.Context) error {
				d, ok := owner.Deadline()
				if !ok || time.Until(d) > presetconsent.MaxLifetime {
					t.Error("unbounded owner")
				}
				close(f.done)
				return nil
			}
			err := runPresetImport(ctx, importURL(adapter), func(owner context.Context, r presetimport.Request) (presetImportOwner, error) {
				if r.Adapter() != adapter || r.Origin() != "https://vault.example" {
					t.Error("request binding changed")
				}
				return f, nil
			})
			if err != nil || f.closed != 1 {
				t.Fatal("owner not closed exactly once")
			}
		})
	}
}

func TestPresetImportCancellationAndRedaction(t *testing.T) {
	for _, scenario := range []string{"cancelled-before", "factory", "browser", "cancelled-after", "unsupported"} {
		t.Run(scenario, func(t *testing.T) {
			ctx, cancel := context.WithCancel(context.Background())
			defer cancel()
			f := &importOwnerFixture{done: make(chan struct{})}
			f.open = func(context.Context) error {
				if scenario == "browser" {
					return errors.New("PRIVATE_URL_AND_PATH")
				}
				cancel()
				return nil
			}
			calls := 0
			if scenario == "cancelled-before" {
				cancel()
			}
			err := runPresetImport(ctx, importURL("bambu"), func(context.Context, presetimport.Request) (presetImportOwner, error) {
				calls++
				if scenario == "factory" {
					return nil, errors.New("PRIVATE_URL_AND_PATH")
				}
				if scenario == "unsupported" {
					return nil, presetconsent.Code("source_platform_unsupported")
				}
				return f, nil
			})
			if err != nil && strings.Contains(err.Error(), "PRIVATE") {
				t.Fatal("private error leaked")
			}
			if scenario == "cancelled-before" && calls != 0 {
				t.Fatal("cancelled request started")
			}
			if scenario == "cancelled-after" && err != nil {
				t.Fatal(err)
			}
			if (scenario == "browser" || scenario == "cancelled-after") && f.closed != 1 {
				t.Fatal("owner leaked")
			}
			if scenario == "unsupported" && (err == nil || err.Error() != "preset_import_platform_unsupported") {
				t.Fatal("unsupported platform was not identified")
			}
		})
	}
}

type mustNotRead struct{ t *testing.T }

func (r mustNotRead) Read([]byte) (int, error) { r.t.Fatal("unexpected input read"); return 0, io.EOF }

func TestPresetPrivateWorkersAreExactAndBounded(t *testing.T) {
	for _, arg := range []string{presetworker.Argument, presetui.Argument} {
		var output bytes.Buffer
		if handled, code := dispatchPresetHelper([]string{arg, "extra"}, mustNotRead{t}, &output); !handled || code != 2 || output.Len() != 0 {
			t.Fatal("extra worker arguments accepted")
		}
		if handled, code := dispatchPresetHelper([]string{arg}, strings.NewReader(`{"PRIVATE":"must not echo"}`), &output); !handled || code != 0 || strings.Contains(output.String(), "PRIVATE") {
			t.Fatal("invalid private frame handling")
		}
	}
	if handled, _ := dispatchPresetHelper([]string{importURL("bambu")}, mustNotRead{t}, io.Discard); handled {
		t.Fatal("URI dispatched as private worker")
	}
}
