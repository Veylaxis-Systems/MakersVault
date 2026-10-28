package presetfiles

import (
	"context"
	"io"
	"os"
	"path/filepath"
	"runtime"
	"strings"

	"makersvault/slicer-bridge/internal/printerpreset"
)

// AdapterSource is local-only selection state. No server or browser API may
// decode it. Bundle is one explicit local vendor-index basename; Account is an
// explicitly selected Orca account, or 'user' for Prusa's saved printer directory.
type AdapterSource struct {
	AdapterID, Root, Bundle, Account string `json:"-"`
}

type AdapterDiscovery struct {
	AdapterID    string                    `json:"adapter_id"`
	UserIncluded bool                      `json:"user_included"`
	Selections   []printerpreset.Selection `json:"selections"`
}

func ValidAdapterBundle(adapter, bundle string) bool {
	_, extension, err := adapterDirectory(adapter)
	return err == nil && profileFileName(bundle) && strings.EqualFold(filepath.Ext(bundle), extension)
}

func ValidAdapterAccount(adapter, account string) bool {
	return (adapter == "orca" || adapter == "prusa") && (account == "" || (componentName(account) && (adapter != "prusa" || account == "user")))
}

func (d AdapterDiscovery) Validate(adapter string, userIncluded bool) bool {
	if (adapter != "orca" && adapter != "prusa") || d.AdapterID != adapter || d.UserIncluded != userIncluded || d.Selections == nil || !ValidSelections(d.Selections, MaxEntries) {
		return false
	}
	for i, p := range d.Selections {
		if !userIncluded && p.Kind == printerpreset.User {
			return false
		}
		if i > 0 {
			previous := d.Selections[i-1]
			if previous.Kind > p.Kind || (previous.Kind == p.Kind && previous.Name >= p.Name) {
				return false
			}
		}
	}
	return true
}

func adapterDirectory(adapter string) (string, string, error) {
	switch adapter {
	case "orca":
		return "system", ".json", nil
	case "prusa":
		return "vendor", ".ini", nil
	default:
		return "", "", Code("source_selection_invalid")
	}
}

// heldSource pins every ancestor of a selected adapter read. Child paths are
// resolved relative to held handles; no profile-supplied value becomes a path.
type heldSource struct {
	dirs   []*directory
	before []os.FileInfo
}

func newHeldSource(ctx context.Context, root string) (*heldSource, error) {
	if runtime.GOOS != "linux" && runtime.GOOS != "windows" {
		return nil, Code("source_platform_unsupported")
	}
	if !rootName(root) {
		return nil, Code("source_path_invalid")
	}
	d, err := openDirectory(ctx, root)
	if err != nil {
		return nil, err
	}
	s := &heldSource{}
	if err = s.hold(d); err != nil {
		d.close()
		return nil, err
	}
	return s, nil
}
func (s *heldSource) hold(d *directory) error {
	before, err := d.file.Stat()
	if err != nil {
		return Code("source_unavailable")
	}
	s.dirs = append(s.dirs, d)
	s.before = append(s.before, before)
	return nil
}
func (s *heldSource) child(ctx context.Context, parent *directory, name string) (*directory, error) {
	d, err := parent.child(ctx, name)
	if err != nil {
		return nil, err
	}
	if err = s.hold(d); err != nil {
		d.close()
		return nil, err
	}
	return d, nil
}
func (s *heldSource) close() {
	for i := len(s.dirs) - 1; i >= 0; i-- {
		s.dirs[i].close()
	}
}
func (s *heldSource) check(ctx context.Context) error {
	for i, d := range s.dirs {
		if !unchanged(d.file, s.before[i]) {
			return Code("source_changed")
		}
	}
	return check(ctx)
}

// ListAdapterBundles is metadata-only and returns local choice names, not source
// profiles. A missing directory is an error, not an automatic fallback scan.
func ListAdapterBundles(ctx context.Context, adapter, root string) ([]string, error) {
	ctx, cancel := context.WithTimeout(ctx, printerpreset.MaxDuration)
	defer cancel()
	dirname, extension, err := adapterDirectory(adapter)
	if err != nil {
		return nil, err
	}
	held, err := newHeldSource(ctx, root)
	if err != nil {
		return nil, err
	}
	defer held.close()
	dir, err := held.child(ctx, held.dirs[0], dirname)
	if err != nil {
		return nil, err
	}
	names, err := listExtension(ctx, dir, MaxEntries, extension)
	if err != nil {
		return nil, err
	}
	if err = held.check(ctx); err != nil {
		return nil, err
	}
	return names, nil
}

func DiscoverAdapter(ctx context.Context, source AdapterSource) (*AdapterDiscovery, error) {
	discovery, _, err := scanAdapter(ctx, source, nil)
	return discovery, err
}

func SelectAdapter(ctx context.Context, source AdapterSource, picks []printerpreset.Selection) ([]printerpreset.Candidate, error) {
	if len(picks) == 0 || !ValidSelections(picks, MaxSelected) {
		return nil, Code("source_selection_invalid")
	}
	_, candidates, err := scanAdapter(ctx, source, picks)
	return candidates, err
}

type layoutCatalog interface {
	Selections(string) ([]printerpreset.Selection, error)
	Resolve(string, printerpreset.Kind, string) (printerpreset.Candidate, error)
}

func scanAdapter(ctx context.Context, source AdapterSource, picks []printerpreset.Selection) (*AdapterDiscovery, []printerpreset.Candidate, error) {
	ctx, cancel := context.WithTimeout(ctx, printerpreset.MaxDuration)
	defer cancel()
	dirname, _, err := adapterDirectory(source.AdapterID)
	if err != nil {
		return nil, nil, err
	}
	if !ValidAdapterBundle(source.AdapterID, source.Bundle) || !ValidAdapterAccount(source.AdapterID, source.Account) {
		return nil, nil, Code("source_selection_invalid")
	}
	held, err := newHeldSource(ctx, source.Root)
	if err != nil {
		return nil, nil, err
	}
	defer held.close()
	root := held.dirs[0]
	system, err := held.child(ctx, root, dirname)
	if err != nil {
		return nil, nil, err
	}
	const namespace = "chosen-adapter-bundle" // not a path, vendor filename or account
	var catalog layoutCatalog
	if source.AdapterID == "orca" {
		c := printerpreset.NewOrca(ctx)
		catalog = c
		var manifest *BambuManifest
		err = readProfileFile(ctx, system, source.Bundle, func(r io.Reader) error {
			data, err := c.ReadIndex(r)
			if err != nil {
				return err
			}
			manifest, err = ParseOrcaManifest(ctx, data)
			return err
		})
		if err != nil {
			return nil, nil, err
		}
		if len(manifest.Machines) > 0 {
			vendor, err := held.child(ctx, system, strings.TrimSuffix(source.Bundle, filepath.Ext(source.Bundle)))
			if err != nil {
				return nil, nil, err
			}
			machine, err := held.child(ctx, vendor, "machine")
			if err != nil {
				return nil, nil, err
			}
			for _, entry := range manifest.Machines {
				if printerpreset.IsBambuScriptTemplate(entry.Name) {
					continue
				}
				if err = loadBoundFile(ctx, machine, entry.File, entry.Name, printerpreset.Source{Namespace: namespace, Kind: printerpreset.System, BundleVersion: manifest.BundleVersion}, c); err != nil {
					return nil, nil, err
				}
			}
		}
		if source.Account != "" {
			current := root
			for _, name := range []string{"user", source.Account, "machine"} {
				current, err = held.child(ctx, current, name)
				if err != nil {
					return nil, nil, err
				}
			}
			files, err := listJSON(ctx, current, MaxEntries-len(manifest.Machines)-1)
			if err != nil {
				return nil, nil, err
			}
			for _, name := range files {
				if err = loadSavedUserFile(ctx, current, name, printerpreset.Source{Namespace: namespace, Kind: printerpreset.User}, c); err != nil {
					return nil, nil, err
				}
			}
		}
	} else {
		c := printerpreset.NewPrusa(ctx)
		catalog = c
		err = readProfileFile(ctx, system, source.Bundle, func(r io.Reader) error {
			return c.AddBundle(printerpreset.Source{Namespace: namespace, Kind: printerpreset.System}, r)
		})
		if err != nil {
			return nil, nil, err
		}
		if source.Account != "" {
			users, err := held.child(ctx, root, "printer")
			if err != nil {
				return nil, nil, err
			}
			files, err := listExtension(ctx, users, MaxEntries-1, ".ini")
			if err != nil {
				return nil, nil, err
			}
			for _, name := range files {
				err = readProfileFile(ctx, users, name, func(r io.Reader) error {
					return c.AddLocalUserPrinter(printerpreset.Source{Namespace: namespace, Kind: printerpreset.User}, strings.TrimSuffix(name, filepath.Ext(name)), r)
				})
				if err != nil {
					return nil, nil, err
				}
			}
		}
	}
	choices, err := catalog.Selections(namespace)
	if err != nil {
		return nil, nil, err
	}
	result := &AdapterDiscovery{AdapterID: source.AdapterID, UserIncluded: source.Account != "", Selections: choices}
	if !result.Validate(source.AdapterID, source.Account != "") {
		return nil, nil, Code("source_selection_invalid")
	}
	candidates := []printerpreset.Candidate{}
	for _, pick := range picks {
		candidate, err := catalog.Resolve(namespace, pick.Kind, pick.Name)
		if err != nil {
			return nil, nil, err
		}
		candidates = append(candidates, candidate)
	}
	if err = held.check(ctx); err != nil {
		return nil, nil, err
	}
	return result, candidates, nil
}
