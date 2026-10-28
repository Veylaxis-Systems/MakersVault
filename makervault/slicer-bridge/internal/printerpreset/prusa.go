package printerpreset

import (
	"bufio"
	"bytes"
	"context"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"io"
	"sort"
	"strings"
	"unicode/utf8"
)

// PrusaCatalog projects vendor INI bundles and separately selected saved-user
// printer INIs. It has no path, include, executable or network authority.
// Vendor inheritance is ordered (later parent wins, then child); saved-user files
// are complete overrides over slicer defaults, NOT vendor-inheritance fragments.
// We never invent those defaults when required geometry is absent.
type PrusaCatalog struct {
	budget    *Catalog // shared file/byte/time accounting only, not JSON resolution
	documents map[key]prusaDocument
}

type prusaDocument struct {
	source  Source
	fields  map[string]string
	parents []string
}

type iniSection struct {
	name   string
	fields map[string]string
}

type prusaResolved struct {
	fields map[string]value
	levels int
}

var prusaFields = map[string]bool{
	"inherits": true, "bed_shape": true, "max_print_height": true, "nozzle_diameter": true,
	"printer_technology": true, "printer_model": true, "printer_variant": true,
	"schema_version": true, "format_version": true, "config_version": true,
}

func NewPrusa(ctx context.Context) *PrusaCatalog {
	return &PrusaCatalog{budget: NewBambu(ctx), documents: map[key]prusaDocument{}}
}

// ReadIndex charges a reader-owned index to the same operation budget.
func (c *PrusaCatalog) ReadIndex(r io.Reader) ([]byte, error) { return c.budget.ReadIndex(r) }

func (c *PrusaCatalog) read(source Source, r io.Reader, flat bool) ([]iniSection, error) {
	if !label(source.Namespace, false) || !label(source.ApplicationVersion, true) || !label(source.BundleVersion, true) {
		return nil, Code("invalid_source")
	}
	data, err := c.budget.read(r)
	if err != nil {
		return nil, err
	}
	if !utf8.Valid(data) || bytes.ContainsRune(data, 0) {
		return nil, Code("invalid_ini")
	}
	scanner := bufio.NewScanner(bytes.NewReader(data))
	scanner.Buffer(make([]byte, 4096), MaxFileBytes)
	sections := []iniSection{{name: "", fields: map[string]string{}}}
	seenSections := map[string]bool{"": true}
	seenKeys := map[string]bool{}
	lines := 0
	for scanner.Scan() {
		if err := c.budget.check(); err != nil {
			return nil, err
		}
		lines++
		if lines > 200000 {
			return nil, Code("ini_budget_exceeded")
		}
		line := strings.TrimSpace(scanner.Text())
		if line == "" || strings.HasPrefix(line, "#") || strings.HasPrefix(line, ";") {
			continue
		}
		if strings.HasPrefix(line, "[") {
			if flat || !strings.HasSuffix(line, "]") || len(line) > 4096 {
				return nil, Code("invalid_ini_section")
			}
			name := strings.TrimSpace(line[1 : len(line)-1])
			folded := strings.ToLower(name)
			if name == "" || seenSections[folded] || len(sections) >= MaxFiles {
				return nil, Code("ambiguous_ini_section")
			}
			if strings.HasPrefix(folded, "printer:") && !strings.HasPrefix(name, "printer:") {
				return nil, Code("invalid_ini_section")
			}
			seenSections[folded] = true
			seenKeys = map[string]bool{}
			sections = append(sections, iniSection{name: name, fields: map[string]string{}})
			continue
		}
		field, raw, ok := strings.Cut(line, "=")
		field = strings.TrimSpace(field)
		raw = strings.TrimSpace(raw)
		folded := strings.ToLower(field)
		if !ok || !label(field, false) || seenKeys[folded] || len(seenKeys) >= 2048 {
			return nil, Code("invalid_ini_field")
		}
		seenKeys[folded] = true
		section := &sections[len(sections)-1]
		if (flat || strings.HasPrefix(section.name, "printer:")) && (folded == "bed_exclude_area" || strings.HasPrefix(folded, "extruder_printable_")) {
			return nil, Code("unsupported_source_geometry")
		}
		keep := (flat || strings.HasPrefix(section.name, "printer:") || section.name == "vendor") && prusaFields[folded]
		if !keep {
			continue
		}
		if field != folded || len(raw) > 16384 {
			return nil, Code("invalid_ini_field")
		}
		if field == "schema_version" || field == "format_version" {
			return nil, Code("unsupported_source_schema")
		}
		section.fields[field] = raw
	}
	if scanner.Err() != nil {
		return nil, Code("invalid_ini")
	}
	return sections, c.budget.check()
}

// AddBundle accepts only a caller-approved vendor bundle, with hidden templates
// retained for resolution but never offered as selectable printers.
func (c *PrusaCatalog) AddBundle(source Source, r io.Reader) (err error) {
	defer func() {
		if err != nil {
			c.budget.failed = true
		}
	}()
	if source.Kind != System {
		return Code("invalid_source")
	}
	sections, err := c.read(source, r, false)
	if err != nil {
		return err
	}
	version := ""
	for _, s := range sections {
		if s.name == "vendor" {
			version = s.fields["config_version"]
		}
	}
	if !savedUserVersion(version) || (source.BundleVersion != "" && source.BundleVersion != version) {
		return Code("unsupported_bundle_version")
	}
	source.BundleVersion = version
	added := 0
	for _, s := range sections {
		if !strings.HasPrefix(s.name, "printer:") {
			continue
		}
		name := strings.TrimPrefix(s.name, "printer:")
		if !label(name, false) || strings.TrimSpace(name) != name {
			return Code("invalid_machine_identity")
		}
		parents, err := prusaParents(s.fields["inherits"])
		if err != nil {
			return err
		}
		if err := c.add(key{source.Namespace, System, name}, prusaDocument{source, s.fields, parents}); err != nil {
			return err
		}
		added++
	}
	if added == 0 {
		return Code("no_printer_presets")
	}
	return c.budget.check()
}

// AddLocalUserPrinter is only for a confined reader's selected printer directory.
// The exact basename supplies identity because saved-user INIs have no name key.
// It is not sent as a path. The UI must disclose this user-authored label.
func (c *PrusaCatalog) AddLocalUserPrinter(source Source, name string, r io.Reader) (err error) {
	defer func() {
		if err != nil {
			c.budget.failed = true
		}
	}()
	if source.Kind != User || !label(name, false) || strings.TrimSpace(name) != name || strings.HasPrefix(name, "*") {
		return Code("invalid_source")
	}
	sections, err := c.read(source, r, true)
	if err != nil {
		return err
	}
	// Saved files are loaded over Prusa defaults, not by flattening vendor parents.
	// Missing geometry stays unknown even if 'inherits' names an available preset.
	delete(sections[0].fields, "inherits")
	return c.add(key{source.Namespace, User, name}, prusaDocument{source, sections[0].fields, nil})
}

func (c *PrusaCatalog) add(id key, doc prusaDocument) error {
	if _, exists := c.documents[id]; exists {
		return Code("ambiguous_identity")
	}
	if len(c.documents) >= MaxFiles {
		return Code("preset_count_exceeded")
	}
	for _, field := range []string{"printer_model", "printer_variant", "printer_technology"} {
		if !label(doc.fields[field], true) {
			return Code("invalid_identity_field")
		}
	}
	c.documents[id] = doc
	return nil
}

// Semicolon-separated, optionally quoted C-style strings. Unsupported escapes
// fail rather than changing an exact parent identity. Control characters never
// become selectable labels. No path interpretation is performed.
func prusaParents(text string) ([]string, error) {
	result := []string{}
	seen := map[string]bool{}
	for strings.TrimSpace(text) != "" {
		text = strings.TrimLeft(text, " \t")
		var name string
		if text[0] == '"' {
			var out strings.Builder
			closed := false
			i := 1
			for ; i < len(text); i++ {
				ch := text[i]
				if ch == '"' {
					closed = true
					i++
					break
				}
				if ch == '\\' {
					i++
					if i == len(text) || (text[i] != '\\' && text[i] != '"') {
						return nil, Code("invalid_inheritance")
					}
					ch = text[i]
				}
				out.WriteByte(ch)
			}
			if !closed {
				return nil, Code("invalid_inheritance")
			}
			name = out.String()
			text = strings.TrimLeft(text[i:], " \t")
			if text != "" && text[0] != ';' {
				return nil, Code("invalid_inheritance")
			}
		} else {
			end := strings.IndexByte(text, ';')
			if end < 0 {
				name = text
				text = ""
			} else {
				name = text[:end]
				text = text[end:]
			}
		}
		if !label(name, false) || strings.TrimSpace(name) != name || seen[name] || len(result) >= MaxInheritanceDepth {
			return nil, Code("invalid_inheritance")
		}
		seen[name] = true
		result = append(result, name)
		if text != "" {
			text = text[1:]
			if strings.TrimSpace(text) == "" {
				return nil, Code("invalid_inheritance")
			}
		}
	}
	return result, nil
}

func (c *PrusaCatalog) resolve(id key, visiting map[key]bool, depth int, cache map[key]*prusaResolved) (*prusaResolved, error) {
	if err := c.budget.check(); err != nil {
		return nil, err
	}
	if depth > MaxInheritanceDepth {
		return nil, Code("inheritance_depth_exceeded")
	}
	if visiting[id] {
		return nil, Code("inheritance_cycle")
	}
	if cached, ok := cache[id]; ok {
		if depth+cached.levels-1 > MaxInheritanceDepth {
			return nil, Code("inheritance_depth_exceeded")
		}
		return cached, nil
	}
	doc, ok := c.documents[id]
	if !ok {
		return nil, Code("missing_parent")
	}
	visiting[id] = true
	defer delete(visiting, id)
	fields := map[string]value{}
	levels := 1
	// Later parents override earlier ones, including inherited values; child last.
	for _, name := range doc.parents {
		parent, err := c.resolve(key{id.namespace, System, name}, visiting, depth+1, cache)
		if err != nil {
			return nil, err
		}
		levels = max(levels, parent.levels+1)
		for field, v := range parent.fields {
			fields[field] = v
		}
	}
	for field, raw := range doc.fields {
		fields[field] = value{raw, id}
	}
	resolved := &prusaResolved{fields, levels}
	cache[id] = resolved
	return resolved, nil
}

func (c *PrusaCatalog) Selections(namespace string) ([]Selection, error) {
	if err := c.budget.check(); err != nil {
		return nil, err
	}
	result := []Selection{}
	cache := map[key]*prusaResolved{}
	for id := range c.documents {
		if id.namespace != namespace {
			continue
		}
		if _, err := c.resolve(id, map[key]bool{}, 1, cache); err != nil {
			return nil, err
		}
		if !strings.HasPrefix(id.name, "*") {
			result = append(result, Selection{id.kind, id.name})
		}
	}
	sort.Slice(result, func(i, j int) bool {
		if result[i].Kind != result[j].Kind {
			return result[i].Kind < result[j].Kind
		}
		return result[i].Name < result[j].Name
	})
	return result, c.budget.check()
}

func (c *PrusaCatalog) Resolve(namespace string, kind Kind, name string) (Candidate, error) {
	id := key{namespace, kind, name}
	doc, ok := c.documents[id]
	if !ok {
		return Candidate{}, Code("preset_not_found")
	}
	if strings.HasPrefix(name, "*") {
		return Candidate{}, Code("not_selectable")
	}
	resolved, err := c.resolve(id, map[key]bool{}, 1, map[key]*prusaResolved{})
	if err != nil {
		return Candidate{}, err
	}
	fields := resolved.fields
	result := Candidate{SchemaVersion: 1, AdapterID: "prusa", ParserVersion: "prusa-projection-1", Source: Identity{Name: name, Kind: kind, ApplicationVersion: doc.source.ApplicationVersion, BundleVersion: doc.source.BundleVersion}, Technology: "unknown", Provenance: Provenance{"unknown", "unknown", "unknown", "unknown"}, Reasons: []Code{}}
	result.Source.Model, _ = fields["printer_model"].raw.(string)
	result.Source.Variant, _ = fields["printer_variant"].raw.(string)
	if fields["printer_technology"].raw == "FFF" {
		result.Technology = "fdm"
	} else {
		result.Reasons = append(result.Reasons, "unsupported_technology")
	}
	geometry := map[string]value{}
	for source, target := range map[string]string{"bed_shape": "printable_area", "max_print_height": "printable_height", "nozzle_diameter": "nozzle_diameter"} {
		v, exists := fields[source]
		if !exists {
			continue
		}
		if source != "max_print_height" {
			text, _ := v.raw.(string)
			parts := strings.Split(text, ",")
			items := make([]any, len(parts))
			for i, p := range parts {
				items[i] = strings.TrimSpace(p)
			}
			v.raw = items
			if source == "nozzle_diameter" && len(parts) > 1 {
				result.Reasons = append(result.Reasons, "unsupported_multiple_tools")
			}
		}
		geometry[target] = v
	}
	// Prusa 2.9.6's printer layout contract contains bed_shape, not exclusion
	// polygons. An absent exclusion field means none in that format, not hardware
	// clearance certification. Unknown/new format markers were refused on input.
	geometry["bed_exclude_area"] = value{[]any{}, id}
	result.normalize(geometry, id)
	sort.Slice(result.Reasons, func(i, j int) bool { return result.Reasons[i] < result.Reasons[j] })
	data, err := json.Marshal(result)
	if err != nil {
		return Candidate{}, Code("invalid_projection")
	}
	sum := sha256.Sum256(data)
	result.Fingerprint = hex.EncodeToString(sum[:])
	return result, c.budget.check()
}
