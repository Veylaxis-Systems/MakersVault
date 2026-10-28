package presetconsent

import (
	"context"
	"strings"

	"makersvault/slicer-bridge/internal/presetfiles"
	"makersvault/slicer-bridge/internal/presetworker"
)

func adapterName(adapter string) string {
	return map[string]string{"bambu": "Bambu Studio", "orca": "OrcaSlicer", "prusa": "PrusaSlicer"}[adapter]
}

func (s *Session) bundleChoices(ctx context.Context, adapter, root string) ([]selection, error) {
	response, err := s.backend.run(ctx, presetworker.Request{Operation: "adapter-bundles", AdapterID: adapter, Root: root})
	if err != nil {
		return nil, err
	}
	if len(response.Names) > presetfiles.MaxEntries {
		return nil, Code("consent_source_invalid")
	}
	items := []selection{}
	seen := map[string]bool{}
	for i, name := range response.Names {
		folded := strings.ToLower(name)
		if !presetfiles.ValidAdapterBundle(adapter, name) || seen[folded] || (i > 0 && name <= response.Names[i-1]) {
			return nil, Code("consent_source_invalid")
		}
		seen[folded] = true
		items = append(items, selection{label: name, bundle: name})
	}
	return items, nil
}
