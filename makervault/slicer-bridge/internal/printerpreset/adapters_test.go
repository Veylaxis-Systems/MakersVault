package printerpreset

import (
	"context"
	"encoding/json"
	"fmt"
	"os"
	"strings"
	"testing"
)

func orcaFixture(t *testing.T) *Catalog {
	t.Helper()
	c := NewOrca(context.Background())
	for _, name := range []string{"orca-base.json", "orca-child.json"} {
		data, err := os.ReadFile("testdata/" + name)
		if err != nil {
			t.Fatal(err)
		}
		if err = c.Add(Source{Namespace: "fixture", Kind: System, BundleVersion: "2.4.2-fixture"}, strings.NewReader(string(data))); err != nil {
			t.Fatal(err)
		}
	}
	return c
}

func prusaFixture(t *testing.T) *PrusaCatalog {
	t.Helper()
	c := NewPrusa(context.Background())
	data, err := os.ReadFile("testdata/prusa-bundle.ini")
	if err != nil {
		t.Fatal(err)
	}
	if err = c.AddBundle(Source{Namespace: "fixture", Kind: System}, strings.NewReader(string(data))); err != nil {
		t.Fatal(err)
	}
	return c
}

func assertProjectionPrivacy(t *testing.T, c Candidate) {
	t.Helper()
	data, err := json.Marshal(c)
	if err != nil {
		t.Fatal(err)
	}
	for _, private := range []string{"fixture-private", "Namespace", "inherits", "start_gcode", "access_code", "printhost_apikey", "bed_custom_model"} {
		if strings.Contains(string(data), private) {
			t.Fatalf("private field leaked: %s", private)
		}
	}
}

func TestOrcaIndependentProjection(t *testing.T) {
	c := orcaFixture(t)
	choices, err := c.Selections("fixture")
	if err != nil || len(choices) != 1 || choices[0].Name != "Fixture Orca 0.6" {
		t.Fatal(choices, err)
	}
	p, err := c.Resolve("fixture", System, choices[0].Name)
	if err != nil {
		t.Fatal(err)
	}
	if !p.Complete() || p.AdapterID != "orca" || p.ParserVersion != "orca-projection-1" || *p.Nozzle != 0.6 || *p.Height != 250 || p.Bed[2] != (Point{220, 200}) || *p.SourceOrigin != (Point{-110, -100}) || p.Provenance.Bed != "inherited" || p.Provenance.Nozzle != "source" {
		t.Fatalf("wrong independent Orca projection: %+v", p)
	}
	assertProjectionPrivacy(t, p)
}

func TestOrcaInheritanceFailures(t *testing.T) {
	for _, fault := range []string{"missing", "renamed", "cycle", "duplicate", "schema"} {
		t.Run(fault, func(t *testing.T) {
			c := orcaFixture(t)
			switch fault {
			case "missing":
				delete(c.documents, key{"fixture", System, "Fixture Orca base"})
			case "renamed":
				c.documents[key{"fixture", System, "Fixture Orca renamed"}] = c.documents[key{"fixture", System, "Fixture Orca base"}]
				delete(c.documents, key{"fixture", System, "Fixture Orca base"})
			case "cycle":
				c.documents[key{"fixture", System, "Fixture Orca base"}].fields["inherits"] = "Fixture Orca 0.6"
			case "duplicate":
				if err := c.Add(Source{Namespace: "fixture", Kind: System}, strings.NewReader(`{"type":"machine","name":"Fixture Orca base"}`)); err == nil {
					t.Fatal("duplicate accepted")
				}
			case "schema":
				if err := c.Add(Source{Namespace: "fixture", Kind: System}, strings.NewReader(`{"type":"machine","name":"unknown","schema_version":2}`)); err == nil {
					t.Fatal("unknown schema accepted")
				}
			}
			if _, err := c.Selections("fixture"); err == nil {
				t.Fatal("invalid Orca catalog resolved")
			}
		})
	}
}

func TestPrusaOrderedParentsAndPrivacy(t *testing.T) {
	c := prusaFixture(t)
	choices, err := c.Selections("fixture")
	if err != nil || len(choices) != 1 || choices[0].Name != "Fixture Prusa 0.4" {
		t.Fatal(choices, err)
	}
	p, err := c.Resolve("fixture", System, choices[0].Name)
	if err != nil {
		t.Fatal(err)
	}
	if !p.Complete() || p.AdapterID != "prusa" || *p.Height != 260 || *p.Nozzle != 0.4 || p.Bed[2] != (Point{250, 210}) || *p.SourceOrigin != (Point{-125, -105}) || p.Provenance.Height != "inherited" || p.Provenance.Nozzle != "source" || p.Source.BundleVersion != "1.2.3" {
		t.Fatalf("wrong Prusa parent precedence: %+v", p)
	}
	assertProjectionPrivacy(t, p)
	if _, err := c.Resolve("fixture", System, "*geometry*"); err != Code("not_selectable") {
		t.Fatal("hidden template selectable", err)
	}
	// Swap the ordered parents: the previously earlier geometry parent now wins.
	doc := c.documents[key{"fixture", System, "Fixture Prusa 0.4"}]
	doc.parents = []string{"*height*", "*mechanism*"}
	c.documents[key{"fixture", System, "Fixture Prusa 0.4"}] = doc
	p, err = c.Resolve("fixture", System, "Fixture Prusa 0.4")
	if err != nil || *p.Height != 250 {
		t.Fatal("parent order ignored", err)
	}
}

func TestPrusaSavedUserIsNotVendorFragment(t *testing.T) {
	c := prusaFixture(t)
	err := c.AddLocalUserPrinter(Source{Namespace: "fixture", Kind: User}, "User fixture", strings.NewReader("inherits = Fixture Prusa 0.4\nprinter_technology = FFF\nnozzle_diameter = 0.8\n"))
	if err != nil {
		t.Fatal(err)
	}
	p, err := c.Resolve("fixture", User, "User fixture")
	if err != nil {
		t.Fatal(err)
	}
	if p.Complete() || p.Bed != nil || p.Height != nil || *p.Nozzle != 0.8 {
		t.Fatal("invented saved-user defaults or inherited vendor geometry")
	}
	full := "printer_technology = FFF\nbed_shape = 0x0,100x0,100x90,0x90\nmax_print_height = 80\nnozzle_diameter = 0.4\nprinthost_apikey = fixture-private-key\n"
	if err = c.AddLocalUserPrinter(Source{Namespace: "fixture", Kind: User}, "Complete user", strings.NewReader(full)); err != nil {
		t.Fatal(err)
	}
	p, err = c.Resolve("fixture", User, "Complete user")
	if err != nil || !p.Complete() || p.Provenance.Bed != "source" {
		t.Fatal("full user projection", err, p)
	}
	assertProjectionPrivacy(t, p)
}

func TestPrusaMalformedBundlesPoisonCatalog(t *testing.T) {
	for name, body := range map[string]string{
		"duplicate":         "[printer:A]\nnozzle_diameter=0.4\nnozzle_diameter=0.6",
		"duplicate-section": "[printer:A]\n[printer:A]",
		"case-alias":        "[printer:A]\nBed_shape=0x0,1x0,1x1",
		"invalid-utf8":      "[printer:A]\nname=\xff",
		"unknown-schema":    "[printer:A]\nschema_version=2",
		"extension":         "[printer:A]\nbed_exclude_area=0x0,1x0,1x1",
		"broken-quote":      "[printer:A]\ninherits=\"broken",
		"empty-parent":      "[printer:A]\ninherits=A;",
		"repeat-parent":     "[printer:A]\ninherits=A;A",
		"missing-value":     "[printer:A]\ninvalid",
	} {
		t.Run(name, func(t *testing.T) {
			c := NewPrusa(context.Background())
			err := c.AddBundle(Source{Namespace: "n", Kind: System}, strings.NewReader("[vendor]\nconfig_version=1.2.3\n"+body))
			if err == nil {
				t.Fatal("invalid bundle accepted")
			}
			if _, err = c.Selections("n"); err != Code("catalog_incomplete") {
				t.Fatal("partial catalog escaped", err)
			}
		})
	}
}

func TestPrusaResolutionFailures(t *testing.T) {
	for name, body := range map[string]string{"missing": "[printer:A]\ninherits=absent", "cycle": "[printer:A]\ninherits=B\n[printer:B]\ninherits=A"} {
		t.Run(name, func(t *testing.T) {
			c := NewPrusa(context.Background())
			if err := c.AddBundle(Source{Namespace: "n", Kind: System}, strings.NewReader("[vendor]\nconfig_version=1.2.3\n"+body)); err != nil {
				t.Fatal(err)
			}
			if _, err := c.Selections("n"); err == nil {
				t.Fatal("bad graph resolved")
			}
		})
	}
	c := NewPrusa(context.Background())
	var text strings.Builder
	text.WriteString("[vendor]\nconfig_version=1.2.3\n[printer:*P0*]\nmax_print_height=1\n")
	for i := 1; i <= MaxInheritanceDepth; i++ {
		fmt.Fprintf(&text, "[printer:*P%d*]\ninherits=*P%d*\n", i, i-1)
	}
	if err := c.AddBundle(Source{Namespace: "n", Kind: System}, strings.NewReader(text.String())); err != nil {
		t.Fatal(err)
	}
	// Seed the cache with the short path, then prove it cannot hide a deep chain.
	cache := map[key]*prusaResolved{}
	if _, err := c.resolve(key{"n", System, "*P0*"}, map[key]bool{}, 1, cache); err != nil {
		t.Fatal(err)
	}
	if _, err := c.resolve(key{"n", System, fmt.Sprintf("*P%d*", MaxInheritanceDepth)}, map[key]bool{}, 1, cache); err != Code("inheritance_depth_exceeded") {
		t.Fatal("cached path bypassed depth budget", err)
	}
}

func TestPrusaIncompleteAndCancelled(t *testing.T) {
	for name, change := range map[string]string{"multiple": "nozzle_diameter=0.4,0.4", "resin": "printer_technology=SLA", "bed": "bed_shape=0x0,10x10,0x10,10x0", "nan": "max_print_height=nan"} {
		t.Run(name, func(t *testing.T) {
			c := prusaFixture(t)
			doc := c.documents[key{"fixture", System, "Fixture Prusa 0.4"}]
			field, raw, _ := strings.Cut(change, "=")
			doc.fields[field] = raw
			p, err := c.Resolve("fixture", System, "Fixture Prusa 0.4")
			if err != nil || p.Complete() {
				t.Fatal("invalid geometry completed", err, p)
			}
		})
	}
	ctx, cancel := context.WithCancel(context.Background())
	cancel()
	c := NewPrusa(ctx)
	if err := c.AddBundle(Source{Namespace: "n", Kind: System}, strings.NewReader("")); err != Code("cancelled") {
		t.Fatal(err)
	}
}

func TestPrusaQuotedParentNames(t *testing.T) {
	got, err := prusaParents(`"A;B"; "quoted\"name";plain`)
	if err != nil || len(got) != 3 || got[0] != "A;B" || got[1] != `quoted"name` {
		t.Fatal(got, err)
	}
	for _, bad := range []string{`"A"garbage`, `"control\nname"`, `A;;B`, `A ;B`, `""`, `"open`} {
		if _, err := prusaParents(bad); err == nil {
			t.Fatal("invalid parents accepted")
		}
	}
}

func FuzzPrusaBundle(f *testing.F) {
	f.Add("[vendor]\nconfig_version=1.2.3\n[printer:Example]\nprinter_technology=FFF\n")
	f.Add("[vendor]\nconfig_version=1.2.3\n[printer:A]\ninherits=A\n")
	f.Fuzz(func(t *testing.T, text string) {
		if len(text) > 1<<16 {
			t.Skip()
		}
		c := NewPrusa(context.Background())
		if c.AddBundle(Source{Namespace: "fuzz", Kind: System}, strings.NewReader(text)) == nil {
			picks, err := c.Selections("fuzz")
			if err == nil {
				for _, p := range picks {
					_, _ = c.Resolve("fuzz", p.Kind, p.Name)
				}
			}
		}
	})
}
